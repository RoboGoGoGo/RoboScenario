"""Record installed sensors and optional external cameras from replayed robot trials."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from roboassets.sensors import (
    CameraMount,
    ForceMount,
    ImuMount,
    LidarMount,
    TactileMount,
    mount_record,
    sensor_mounts,
)
from robophysics.camera import Pinhole, camera_ticks
from robophysics.lidar import scan
from robophysics.mounted_sensors import inertial_sample
from robophysics.scene import StaticScene

from .room_rgbd_capture import local_file, sha256, validate_calibration
from .sensor_rig import SceneRig
from .sensor_sources import recordings

LEGACY = "roboscenario.sensors/1"
FORMAT = "roboscenario.sensors/2"


def inventory(asset):
    return {m.name: mount_record(m) for m in sensor_mounts(asset)}


def _missing_depth(frame, min_depth_m, max_depth_m):
    """Count depth gaps and clipping artefacts for an optional sensor range."""
    invalid = ~np.isfinite(frame.depth) | (frame.depth <= 0) | (frame.depth < min_depth_m)
    if max_depth_m:
        # In enclosed rooms raster cracks can be unlabeled background pixels.
        # Count them too, but leave genuine background unchanged on a tie.
        return np.count_nonzero(invalid | (frame.depth > max_depth_m))
    return np.count_nonzero((frame.instance != 0) & invalid)


def render_views(renderer, scene, calibrations, overscan_px=0, *, min_depth_m=0, max_depth_m=0):
    """Move raster clipping outside the sensor window without changing its rays."""
    if not overscan_px:
        return renderer.render(scene, calibrations)

    from robographics import Frame
    from robographics.profiles import resized

    # Thin triangles clipped against a small viewport can leave streaks from
    # distant geometry over a near object. Move the principal point by the
    # border width and take the same pixel window from every rendered channel.
    def padded(views, border):
        lenses = {}
        for name, cal in views.items():
            k = np.array(cal["K"], dtype=float)
            k[:2, 2] += border
            lenses[name] = dict(
                cal,
                width=cal["width"] + 2 * border,
                height=cal["height"] + 2 * border,
                K=k.tolist(),
            )
        window = slice(border, -border)
        return {
            name: Frame(*(channel[window, window] for channel in frame))
            for name, frame in renderer.render(scene, lenses).items()
        }

    frames = padded(calibrations, overscan_px)
    bounded = min_depth_m or max_depth_m
    # A clipped triangle can give a small positive distance even for a
    # distant wire. Move the viewport edge, then try odd magnifications
    # whose centre subpixels lie on the original rays. Never clamp depths
    # or combine colour, labels and depth from different passes.
    for name, frame in frames.items():
        missing = _missing_depth(frame, min_depth_m, max_depth_m)
        if not missing:
            continue
        cal = calibrations[name]
        if bounded and max(cal["width"], cal["height"]) + 2 * (overscan_px + 32) <= 4096:
            retry = padded({name: cal}, overscan_px + 32)[name]
            count = _missing_depth(retry, min_depth_m, max_depth_m)
            if count < missing:
                frames[name], missing = retry, count
        scales = (3, 5) if bounded else (3,)
        # Resolve isolated subpixel cracks at policy resolution. Bound the
        # cost of this final pass for larger lenses and open backgrounds.
        if max_depth_m and 0 < missing <= 4 and cal["width"] * cal["height"] <= 65536:
            scales += (11,)
        for scale in scales:
            size = (scale * cal["width"], scale * cal["height"])
            if not missing or max(size) > 4096:
                break
            high = renderer.render(scene, {name: resized(cal, size)})[name]
            center = slice(scale // 2, None, scale)
            retry = Frame(*(channel[center, center] for channel in high))
            count = _missing_depth(retry, min_depth_m, max_depth_m)
            if count < missing:
                frames[name], missing = retry, count
    return frames


def _store(root, folder, name, arrays, verify):
    if verify:
        path = local_file(root, f"{folder}/{name}")
        with np.load(path, allow_pickle=False) as stored:
            if sorted(stored.files) != sorted(arrays):
                raise ValueError(f"Changed channels in {path}")
            for key, array in arrays.items():
                old = stored[key]
                if old.dtype != array.dtype or not np.array_equal(old, array, equal_nan=True):
                    raise ValueError(f"Sensor replay mismatch in {path} at {key}")
    else:
        path = root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            np.savez_compressed(stream, **arrays)
    return sha256(path)


def _laser(source, mount, pose):
    scene, cargo = source.laser_scene(mount.name)
    if scene is None:
        rings = len(mount.elevations_deg)
        shape = (mount.beams,) if rings == 1 else (rings, mount.beams)
        return np.full(shape, np.inf), np.full(shape, -1, dtype=np.int64), []
    params = dict(
        beams=mount.beams,
        elevations_deg=mount.elevations_deg,
        min_range_m=0,
        max_range_m=mount.max_range_m,
    )
    ranges, ids = scan(scene, pose, **params)
    if cargo:
        other, labels = scan(StaticScene(cargo), pose, **params)
        closer = other < ranges
        ids[closer] = labels[closer] + len(scene.shapes)
        ranges[closer] = other[closer]
    blocked = ranges < mount.min_range_m
    ranges[blocked] = np.inf
    ids[blocked] = -1
    return ranges, ids, [s.name for s in (*scene.shapes, *cargo)]


class Rig:
    """One synchronized group for a single robot. No GPU initialization for laser-only trials."""

    def __init__(self, source, config, legacy=False):
        self.source = source
        self.config = config
        self.legacy = legacy
        self.scene = SceneRig(source, config, legacy)
        self.mounts = self.scene.mounts
        self.imu = any(isinstance(m, ImuMount) for m in self.mounts.values())
        self.effects_config = dict(config["effects"])
        self.range_sigma = self.effects_config.pop("lidar_sigma_m", 0.0)
        self.range_dropout = self.effects_config.pop("lidar_dropout", 0.0)
        if not 0 <= self.range_sigma < np.inf or not 0 <= self.range_dropout <= 1:
            raise ValueError("Invalid LiDAR noise or dropout")
        self.views = {}
        self.view = None
        if legacy and config["room_camera"]:
            self.views["room"] = source.legacy_observer()
        for m in self.mounts.values():
            if isinstance(m, CameraMount):
                self.views[m.name] = Pinhole(
                    m.width, m.height, m.eye_m, m.target_m, up=m.up, fovy=m.fovy_deg
                )
        if not self.views and not self.mounts:
            raise ValueError("No sensors selected")
        sizes = config.get("policy_sizes", {})
        if not isinstance(sizes, dict) or set(sizes) - self.views.keys():
            raise ValueError("Specify sizes only for selected cameras")
        if self.views:
            from robographics.sensors import SensorEffects, SensorRenderer

            self.effects = SensorEffects(**self.effects_config)
            self.view = source.visuals()
            if "profile" in config:
                from robographics.profiles import policy_renderer, resolution

                # Match the overhead shadows in kitchen replays without changing
                # the rendering profile of existing open-room captures.
                if "kitchen_enclosure" in self.scene.places:
                    self.renderer = SensorRenderer(quality="studio", shadow_size=1024)
                else:
                    self.renderer = policy_renderer()
                self.sizes = {}
                for name in self.views:
                    size = sizes.get(name, config.get("policy_size"))
                    if size is not None:
                        self.sizes[name] = resolution(size)
            else:
                self.renderer = SensorRenderer(shadow_size=1024)
        # Same mounting offsets for matched trials. Never use task outcomes or object poses.
        self.offsets = {}
        for name in self.views:
            rng = np.random.default_rng([config["seed"], *name.encode()])
            self.offsets[name] = rng.uniform(-1, 1, 3) * config["jitter_mm"] / 1000

    def sample(self, tick):
        s = self.source
        if self.imu:
            # Native ticks even for a decimated recording. No future states.
            earlier, _ = self.scene.pose(max(0, tick - 2), None)
            previous, _ = self.scene.pose(max(0, tick - 1), None)
        poses, obs = self.scene.pose(tick, self.view if self.views else None)
        meta, labels, parents = {}, {}, {"room": np.eye(4)}
        for name, m in self.mounts.items():
            t = poses[name]
            if isinstance(m, CameraMount):
                parents[name] = t
                continue
            meta[name] = {"sensor_to_world": t.tolist()}
            if isinstance(m, ImuMount):
                obs[name + "_specific_force_m_s2"], obs[name + "_gyro_rad_s"] = inertial_sample(
                    t, previous[name], earlier[name], 1 / s.hz
                )
            elif isinstance(m, (ForceMount, TactileMount)):
                loads = s.loads[tick, self.scene.cells[name]]
                if isinstance(m, ForceMount):
                    obs[name + "_force_n"] = t[:3, :3].T @ loads[:, :3].sum(axis=0)
                else:
                    obs[name + "_normal_n"] = loads[:, 3]
            elif isinstance(m, LidarMount):
                ranges, ids, shapes = _laser(self.scene, m, t)
                self.shapes[name] = shapes
                if self.range_sigma or self.range_dropout:
                    rng = np.random.default_rng([self.config["seed"], tick, *m.name.encode()])
                    ranges += rng.normal(0, self.range_sigma, ranges.shape)
                    invalid = (
                        (ranges < m.min_range_m)
                        | (ranges > m.max_range_m)
                        | (rng.random(ranges.shape) < self.range_dropout)
                    )
                    # Ground-truth hits stay in the separate evaluation stream.
                    ranges[invalid] = np.inf
                obs[m.name + "_range_m"] = ranges
                labels[m.name + "_shape"] = ids
                meta[m.name] = {
                    "sensor_to_world": t.tolist(),
                    "returns": int(np.isfinite(ranges).sum()),
                }
        if self.views:
            self._render(tick, parents, obs, labels, meta)
        return obs, labels, meta

    def calibrations(self, parents):
        calibrations = {}
        for name, lens in self.views.items():
            parent = parents[name].copy()
            parent[:3, 3] += parent[:3, :3] @ self.offsets[name]
            cal = lens.calibration(parent)
            cal["far_clip_m"] = 100.0
            if "profile" in self.config and name in self.sizes:
                from robographics.profiles import resized

                cal = resized(cal, self.sizes[name])
            validate_calibration(cal)
            calibrations[name] = cal
        return calibrations

    def _render(self, tick, parents, obs, labels, meta):
        calibrations = self.calibrations(parents)
        for name, cal in calibrations.items():
            meta[name] = {"calibration": cal}
        frames = render_views(
            self.renderer,
            self.view.scene,
            calibrations,
            self.config.get("overscan_px", 0),
            min_depth_m=self.config.get("min_depth_m", 0),
            max_depth_m=self.config.get("max_depth_m", 0),
        )
        for name, f in frames.items():
            if self.effects_config:
                f = self.effects.apply(
                    f, meta[name]["calibration"], seed=[self.config["seed"], tick, *name.encode()]
                )
            outputs = self.mounts[name].outputs if name in self.mounts else ("rgb", "depth_m")
            if "rgb" in outputs:
                obs[name + "_rgb"] = f.rgb
            if "depth_m" in outputs:
                obs[name + "_depth_m"] = np.where(f.depth > 0, f.depth, np.nan)
            labels[name + "_instance"] = f.instance
            pixels = {}
            for obj in self.source.focus:
                keys = [
                    v for k, v in self.view.labels.items() if k == obj or k.startswith(obj + ".")
                ]
                pixels[obj] = int(np.isin(f.instance, keys).sum())
            meta[name]["visible_pixels"] = pixels

    def record(self, output, index, row, actions, outcome, verify):
        s = self.source
        self.shapes = {}
        ticks = camera_ticks(len(actions), s.hz, self.config["rate"])
        result = {
            "robot": s.base.asset.name,
            "instance": s.base.name,
            "instruction": row["instruction"],
            "outcome": outcome,
            "control_hz": s.hz,
            "action": s.action,
            "controller": row["controller"],
            "mounts": self.scene.records(),
            "offsets_m": {k: v.tolist() for k, v in self.offsets.items()},
            "frames": [],
        }
        if self.legacy:
            result["mounts"] = {
                name: {k: v for k, v in asdict(m).items() if k not in ("on_link", "elevations_deg")}
                for name, m in self.mounts.items()
            }
        else:
            result["start_group"] = self.scene.group
        if s.rig is not None:
            result["joints"] = s.joints
        previous = 0
        missed = {obj: 0 for obj in s.focus}
        for tick in ticks:
            obs, labels, meta = self.sample(tick)
            obs["previous_action"] = actions[previous:tick]
            name = f"{index:03}/{tick:06}.npz"
            result["frames"].append(
                {
                    "file": name,
                    "tick": tick,
                    "time_s": tick / s.hz,
                    "sensors": meta,
                    "observation_sha256": _store(output, "observations", name, obs, verify),
                    "evaluation_sha256": _store(output, "evaluation", name, labels, verify),
                }
            )
            if self.views:
                for obj in missed:
                    if (
                        max(meta[k]["visible_pixels"][obj] for k in self.views)
                        < self.config["min_pixels"]
                    ):
                        missed[obj] += 1
            previous = tick
        if self.views:
            result["instances"] = self.view.labels
            result["frames_without_coverage"] = missed
        if (self.views and "profile" in self.config) or self.config.get("save_overview"):
            from .sensor_demo import motion_metadata, trajectory

            arrays = trajectory(self, len(actions))
            result.update(motion_metadata(self))
            result["trajectory_sha256"] = _store(
                output, "trajectory", f"{index:03}.npz", arrays, verify
            )
        if self.shapes:
            result["lidar_shapes"] = (
                next(iter(self.shapes.values())) if self.legacy else self.shapes
            )
        return result


def capture(
    source,
    output,
    *,
    archive=None,
    rate=10,
    control_hz=None,
    select=None,
    room_camera=False,
    seed=0,
    jitter_mm=0.0,
    effects=None,
    min_pixels=8,
    extra=None,
    profile=None,
    policy_sizes=None,
    policy_size=None,
    overscan_px=0,
    min_depth_m=0,
    max_depth_m=0,
    save_overview=False,
    verify=False,
    _legacy=False,
    _episode=None,
):
    """Generate or independently reproduce all observations, metadata, labels and outcomes."""
    source, output = Path(source), Path(output)
    if not verify and output.exists():
        raise FileExistsError(f"Choose a fresh output directory: {output}")
    if (
        type(seed) is not int
        or seed < 0
        or not np.isfinite(jitter_mm)
        or jitter_mm < 0
        or type(min_pixels) is not int
        or min_pixels < 1
    ):
        raise ValueError("Expected nonnegative seed and jitter and positive pixel threshold")
    config = dict(
        rate=rate,
        control_hz=control_hz,
        select=select,
        room_camera=room_camera,
        seed=seed,
        jitter_mm=jitter_mm,
        effects=effects or {},
        min_pixels=min_pixels,
    )
    if type(overscan_px) is not int or overscan_px < 0:
        raise ValueError("Expected a nonnegative integer overscan in pixels")
    if overscan_px:
        config["overscan_px"] = overscan_px
    if type(min_depth_m) not in (int, float) or not 0 <= min_depth_m < np.inf:
        raise ValueError("Expected a nonnegative finite depth threshold")
    if type(max_depth_m) not in (int, float) or not 0 <= max_depth_m < np.inf:
        raise ValueError("Expected a nonnegative finite depth limit")
    if max_depth_m and max_depth_m <= min_depth_m:
        raise ValueError("The depth limit must exceed the minimum depth")
    if (min_depth_m or max_depth_m) and not overscan_px:
        raise ValueError("A depth retry threshold requires overscan")
    if min_depth_m:
        config["min_depth_m"] = min_depth_m
    if max_depth_m:
        config["max_depth_m"] = max_depth_m
    if not _legacy and (not verify or profile is not None):
        if profile not in (None, "policy"):
            raise ValueError("Expected policy observations")
        config.update(
            profile="policy",
            policy_sizes={} if policy_sizes is None else policy_sizes,
            policy_size=policy_size,
        )
        if save_overview:
            config["save_overview"] = True
    if not _legacy:
        config["extra"] = [] if extra is None else extra
        if not isinstance(config["extra"], list) or not all(
            isinstance(m, dict) for m in config["extra"]
        ):
            raise ValueError("Expected a JSON list of additional sensor declarations")
    source_file = local_file(source, "manifest.json")
    doc = {
        "format": LEGACY if _legacy else FORMAT,
        "source_sha256": sha256(source_file),
        "config": config,
        "archive_sha256": sha256(archive) if archive else None,
        "trials": [],
    }
    rig = None
    records = recordings(source, archive, control_hz) if _episode is None else [_episode]
    for index, (s, row, actions, outcome) in enumerate(records):
        if rig is None or rig.source is not s:
            rig = Rig(s, config, _legacy)
        if not verify and index == 0:
            camera_ticks(len(actions), s.hz, rate)
            output.mkdir(parents=True)
        doc["trials"].append(rig.record(output, index, row, actions, outcome, verify))
    if (
        not doc["trials"]
        or sha256(source_file) != doc["source_sha256"]
        or (archive and sha256(archive) != doc["archive_sha256"])
    ):
        raise ValueError("Empty or changed source")
    payload = json.dumps(doc, indent=2, allow_nan=False) + "\n"
    if verify:
        if json.loads(local_file(output, "manifest.json").read_bytes()) != json.loads(payload):
            raise ValueError("Sensor manifest differs from replay")
    else:
        with (output / "manifest.json").open("x") as stream:
            stream.write(payload)
    return {
        "verified": verify,
        "trials": len(doc["trials"]),
        "samples": sum(len(t["frames"]) for t in doc["trials"]),
        "passed": sum(t["outcome"]["passed"] for t in doc["trials"]),
        "coverage_gaps": [t.get("frames_without_coverage") for t in doc["trials"]],
    }


def audit(source, output, *, archive=None):
    doc = json.loads(local_file(output, "manifest.json").read_bytes())
    if doc["format"] not in (FORMAT, LEGACY):
        raise ValueError("Unknown sensor format")
    return capture(
        source,
        output,
        archive=archive,
        verify=True,
        _legacy=doc["format"] == LEGACY,
        **doc["config"],
    )


def _size(value):
    try:
        width, height = map(int, value.lower().split("x"))
        if 16 <= width <= 4096 and 16 <= height <= 4096:
            return width, height
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use WIDTHxHEIGHT, dimensions 16..4096")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario sensors", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list").add_argument("robot")
    record = sub.add_parser("capture")
    prepare = sub.add_parser(
        "prepare", help="Recover motion from an existing recording and its original source"
    )
    for p in (record, sub.add_parser("verify"), prepare):
        p.add_argument("source", type=Path)
        p.add_argument("output", type=Path)
        p.add_argument("--archive", type=Path)
    record.add_argument(
        "--policy-size", type=_size, help="Default WIDTHxHEIGHT, otherwise each installed lens"
    )
    record.add_argument(
        "--policy-sizes", type=Path, help="JSON camera name to [width,height] overrides"
    )
    record.add_argument(
        "--profile",
        choices=("policy", "demo", "compare"),
        default="policy",
        help="Demo and Compare also produce a separate studio RGB track",
    )
    render = sub.add_parser("render", help="Render from a saved trajectory without physics")
    render.add_argument("output", type=Path)
    demo_keys = ("demo_size", "demo_rate", "samples", "views", "trial", "name")
    for p in (record, render):
        p.add_argument("--demo-size", type=_size, default=(1920, 1080))
        p.add_argument("--demo-rate", type=int, default=30)
        p.add_argument("--samples", type=int, choices=(1, 2, 4), default=2)
        p.add_argument("--views", nargs="+")
        p.add_argument("--trial", type=int)
        p.add_argument("--name", default="studio")
    record.add_argument("--rate", type=int, default=10)
    record.add_argument("--control-hz", type=int)
    record.add_argument("--select", nargs="+")
    record.add_argument("--extra", type=Path, help="JSON list of experimental sensors")
    record.add_argument("--room-camera", action="store_true")
    record.add_argument("--seed", type=int, default=0)
    record.add_argument("--jitter-mm", type=float, default=0.0)
    record.add_argument("--min-pixels", type=int, default=8)
    options = (
        "inverse-k1",
        "rgb-sigma",
        "shot-noise",
        "vignette",
        "depth-sigma-per-m2",
        "depth-step-m",
        "edge-dropout",
        "depth-sigma-m",
        "dropout",
        "lidar-sigma-m",
        "lidar-dropout",
    )
    for key in options:
        record.add_argument("--" + key, type=float)
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    try:
        if command == "list":
            import roboassets as ra

            name = args["robot"]
            report = inventory(
                ra.ggg.loads(Path(name).read_bytes()) if name.endswith(".ggg") else ra.load(name)
            )
        elif command == "render":
            from .sensor_demo import render

            report = render(**args)
        elif command == "prepare":
            from .sensor_motion import prepare

            report = prepare(**args)
        elif command == "verify":
            report = audit(**args)
        else:
            profile = args.pop("profile")
            demo = {k: args.pop(k) for k in demo_keys}
            if args["policy_sizes"] is not None:
                args["policy_sizes"] = json.loads(args["policy_sizes"].read_bytes())
            if args["extra"] is not None:
                args["extra"] = json.loads(args["extra"].read_bytes())
            effects = {k: args.pop(k) for k in (option.replace("-", "_") for option in options)}
            report = capture(
                **args,
                save_overview=profile != "policy",
                effects={k: v for k, v in effects.items() if v is not None},
            )
            if profile != "policy":
                from .sensor_demo import render

                report["demo"] = render(args["output"], **demo)
                report["mode"] = profile
                root = Path.cwd() / "runs"
                output = args["output"].resolve()
                if output.is_relative_to(root):
                    from urllib.parse import quote

                    recording = quote(output.relative_to(root).as_posix())
                    report["replay"] = (
                        f"/sensors?mode={profile}&demo={demo['name']}#{recording}/{demo['trial'] or 0}"
                    )
    except (
        ImportError,
        ValueError,
        RuntimeError,
        OSError,
        KeyError,
        TypeError,
        ArithmeticError,
        BadZipFile,
    ) as exc:
        print(f"roboscenario sensors: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0
