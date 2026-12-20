"""Record installed sensors and optional external cameras from replayed robot trials."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from roboassets.sensors import CameraMount, LidarMount, sensor_mounts
from robophysics.camera import Pinhole, camera_ticks
from robophysics.lidar import scan
from robophysics.scene import StaticScene

from .room_rgbd_capture import local_file, sha256, validate_calibration
from .sensor_sources import recordings

FORMAT = "roboscenario.sensors/1"


def inventory(asset):
    return {
        m.name: {"kind": "rgbd" if isinstance(m, CameraMount) else "lidar", **asdict(m)}
        for m in sensor_mounts(asset)
    }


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
    scene, cargo = source.laser_scene()
    params = dict(beams=mount.beams, min_range_m=0, max_range_m=mount.max_range_m)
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

    def __init__(self, source, config):
        self.source = source
        self.config = config
        available = {m.name: m for m in sensor_mounts(source.base.asset)}
        selected = list(available) if config["select"] is None else config["select"]
        self.effects_config = dict(config["effects"])
        self.range_sigma = self.effects_config.pop("lidar_sigma_m", 0.0)
        self.range_dropout = self.effects_config.pop("lidar_dropout", 0.0)
        if not 0 <= self.range_sigma < np.inf or not 0 <= self.range_dropout <= 1:
            raise ValueError("Invalid LiDAR noise or dropout")
        if len(set(selected)) != len(selected) or set(selected) - available.keys():
            raise ValueError(f"Choose unique installed sensors from {list(available)}")
        self.mounts = [available[k] for k in selected]
        self.views = {}
        self.view = None
        if config["room_camera"]:
            self.views["room"] = source.observer()
        for m in self.mounts:
            if isinstance(m, CameraMount):
                self.views[m.name] = Pinhole(
                    m.width, m.height, m.eye_m, m.target_m, up=m.up, fovy=m.fovy_deg
                )
        if not self.views and not self.mounts:
            raise ValueError("No sensors selected")
        if self.views:
            import robographics as rg
            from robographics.sensors import SensorEffects

            sizes = {(v.width, v.height) for v in self.views.values()}
            if len(sizes) != 1:
                raise ValueError("Select views with matching sizes")
            self.effects = SensorEffects(**self.effects_config)
            self.view = source.visuals()
            self.renderer = rg.Renderer(*sizes.pop(), shadow_size=1024)
        # Same mounting offsets for matched trials. Never use task outcomes or object poses.
        self.offsets = {}
        for name in self.views:
            rng = np.random.default_rng([config["seed"], *name.encode()])
            self.offsets[name] = rng.uniform(-1, 1, 3) * config["jitter_mm"] / 1000

    def sample(self, tick):
        s = self.source
        root, q, obs = s.pose(tick, self.view)
        meta, labels, parents = {}, {}, {"room": np.eye(4)}
        for m in self.mounts:
            t = root @ m.site_frame(s.base.asset, robot=s.rig, positions=q)
            if isinstance(m, LidarMount):
                ranges, ids, self.shapes = _laser(s, m, t)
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
            else:
                parents[m.name] = t
        if self.views:
            self._render(tick, parents, obs, labels, meta)
        return obs, labels, meta

    def _render(self, tick, parents, obs, labels, meta):
        import robographics as rg
        from robographics.sensors import calibrated_camera

        cameras = []
        for name, lens in self.views.items():
            parent = parents[name].copy()
            parent[:3, 3] += parent[:3, :3] @ self.offsets[name]
            cal = lens.calibration(parent)
            cal["far_clip_m"] = 100.0
            validate_calibration(cal)
            cameras.append(calibrated_camera(cal))
            meta[name] = {"calibration": cal}
        batch = self.renderer.render_batch(self.view.scene, cameras)
        for i, name in enumerate(self.views):
            f = rg.Frame(*(channel[i] for channel in batch))
            if self.effects_config:
                f = self.effects.apply(
                    f, meta[name]["calibration"], seed=[self.config["seed"], tick, *name.encode()]
                )
            obs[name + "_rgb"] = f.rgb
            obs[name + "_depth_m"] = np.where(f.depth > 0, f.depth, np.nan)
            labels[name + "_instance"] = f.instance
            pixels = {}
            for obj in self.source.focus:
                keys = [v for k, v in self.view.labels.items() if k.startswith(obj + ".")]
                pixels[obj] = int(np.isin(f.instance, keys).sum())
            meta[name]["visible_pixels"] = pixels

    def record(self, output, index, row, actions, outcome, verify):
        s = self.source
        ticks = camera_ticks(len(actions), s.hz, self.config["rate"])
        result = {
            "robot": s.base.asset.name,
            "instance": s.base.name,
            "instruction": row["instruction"],
            "outcome": outcome,
            "control_hz": s.hz,
            "action": s.action,
            "controller": row["controller"],
            "mounts": {m.name: asdict(m) for m in self.mounts},
            "offsets_m": {k: v.tolist() for k, v in self.offsets.items()},
            "frames": [],
        }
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
        if hasattr(self, "shapes"):
            result["lidar_shapes"] = self.shapes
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
    verify=False,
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
    source_file = local_file(source, "manifest.json")
    doc = {
        "format": FORMAT,
        "source_sha256": sha256(source_file),
        "config": config,
        "archive_sha256": sha256(archive) if archive else None,
        "trials": [],
    }
    rig = None
    for index, (s, row, actions, outcome) in enumerate(recordings(source, archive, control_hz)):
        if rig is None or rig.source is not s:
            rig = Rig(s, config)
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
    if doc["format"] != FORMAT:
        raise ValueError("Unknown sensor format")
    return capture(source, output, archive=archive, verify=True, **doc["config"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario sensors", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list").add_argument("robot")
    record = sub.add_parser("capture")
    for p in (record, sub.add_parser("verify")):
        p.add_argument("source", type=Path)
        p.add_argument("output", type=Path)
        p.add_argument("--archive", type=Path)
    record.add_argument("--rate", type=int, default=10)
    record.add_argument("--control-hz", type=int)
    record.add_argument("--select", nargs="+")
    record.add_argument("--room-camera", action="store_true")
    record.add_argument("--seed", type=int, default=0)
    record.add_argument("--jitter-mm", type=float, default=0.0)
    record.add_argument("--min-pixels", type=int, default=8)
    options = (
        "inverse-k1",
        "rgb-sigma",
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

            report = inventory(ra.load(args["robot"]))
        elif command == "verify":
            report = audit(**args)
        else:
            effects = {k: args.pop(k) for k in (option.replace("-", "_") for option in options)}
            report = capture(**args, effects={k: v for k, v in effects.items() if v is not None})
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
