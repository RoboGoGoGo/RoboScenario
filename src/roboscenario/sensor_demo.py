"""Re-render calibrated RGB from saved scene motion, without a physics replay."""

import json
import re
import struct
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from robophysics.camera import camera_ticks

from .room_rgbd_capture import local_file

FORMAT = "roboscenario.demo/1"


def observer(source):
    """External presentation camera for captures with no recorded camera."""
    from robophysics.camera import Pinhole

    from .sensor_rig import _overview

    m = _overview(source)
    cal = Pinhole(m.width, m.height, m.eye_m, m.target_m, up=m.up, fovy=m.fovy_deg).calibration()
    cal["far_clip_m"] = 100.0
    return cal


def motion_metadata(rig):
    meta = {"instances": rig.view.labels}
    if not rig.views:
        meta["observer"] = observer(rig.source)
    return meta


def trajectory(rig, steps):
    """Snapshot every native tick. Store only transforms differing from reset."""
    from robographics import WorldBatch

    if rig.view is None:
        rig.view = rig.source.visuals()
    external = {} if rig.views else {"overview": observer(rig.source)}
    scene = rig.view.scene
    world = WorldBatch([scene])
    layout = dict(
        places=[(p.name, p.asset.dumps(), p.center, p.yaw) for p in rig.source.places],
        light=asdict(scene.light),
        cameras=list(rig.views or external),
    )
    if getattr(rig.view, "kitchen_detail", False):
        layout["kitchen_surfaces"] = rig.view.KITCHEN_DETAIL
    if signature := getattr(rig.view, "placement_signature", None):
        layout["placement_sha256"] = signature
    offsets, indices, changes, cameras = [0], [], [], []
    for tick in range(steps + 1):
        parents, _ = rig.scene.pose(tick, rig.view)
        cal = external or rig.calibrations({"room": np.eye(4), **parents})
        cameras.append([c["camera_to_world_cv"] for c in cal.values()])
        pose = world.transforms()
        if tick == 0:
            initial = pose
        ids = np.flatnonzero(np.any(pose != initial, axis=(1, 2)))
        offsets.append(offsets[-1] + len(ids))
        indices.append(ids)
        changes.append(pose[ids])
    return dict(
        layout=np.frombuffer(json.dumps(layout, allow_nan=False).encode(), np.uint8),
        initial=initial,
        offsets=np.array(offsets),
        indices=np.concatenate(indices),
        changes=np.concatenate(changes),
        cameras=np.asarray(cameras),
    )


def _png(rgb):
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(data, zlib.crc32(tag)))
        )

    h, w, _ = rgb.shape
    rows = np.zeros((h, 1 + 3 * w), np.uint8)
    rows[:, 1:] = rgb.reshape(h, -1)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 1))
        + chunk(b"IEND", b"")
    )


def _write_png(path, rgb):
    png = _png(rgb)
    with path.open("xb") as stream:
        stream.write(png)
    return sha256(png).hexdigest()


def load_trajectory(root, trial, index):
    """Reconstruct the original scene and verify its saved sparse motion."""
    import roboassets as ra
    import robographics as rg

    payload = local_file(root, f"trajectory/{index:03}.npz").read_bytes()
    if sha256(payload).hexdigest() != trial["trajectory_sha256"]:
        raise ValueError("Trajectory checksum mismatch")
    with np.load(BytesIO(payload), allow_pickle=False) as arrays:
        data = dict(arrays)
    layout = json.loads(data["layout"].tobytes())
    places = [
        ra.Place(name, ra.Asset.loads(asset), center, yaw)
        for name, asset, center, yaw in layout["places"]
    ]
    # Before kitchen/1, packaged groceries and cookware used simpler camera
    # meshes. Different batching can reorder poses even with identical IDs and
    # part counts. A historical trajectory must keep the original ordering.
    detail = layout.get("kitchen_surfaces")
    supported = getattr(ra.Visuals, "KITCHEN_DETAIL", None)
    if detail is not None and (detail != supported or not detail):
        raise ValueError("Unsupported kitchen surfaces. Use the recorded camera environment.")
    from .kitchen.extended import visual_options

    options = visual_options(places)
    if supported:
        options["kitchen_detail"] = detail is not None
    scene = ra.Visuals(places, label_resolution=0, light=rg.Light(**layout["light"]), **options)
    if "placement_sha256" in layout and layout["placement_sha256"] != getattr(
        scene, "placement_signature", None
    ):
        raise ValueError("Recorded placement order differs. Use the recorded camera environment.")
    world = rg.WorldBatch([scene.scene])
    if scene.labels != trial["instances"] or world.transforms().shape != data["initial"].shape:
        raise ValueError("Incompatible visual scene layout")
    return world, places, layout["cameras"], data


def pose_at(data, tick):
    clip = slice(*data["offsets"][tick : tick + 2])
    pose = data["initial"].copy()
    pose[data["indices"][clip]] = data["changes"][clip]
    return pose


def _render_trial(root, folder, trial, index, renderer, rate, views, pool):
    from robographics.profiles import resized

    world, _, names, data = load_trajectory(root, trial, index)
    selected = names if views is None else views
    if not selected or len(set(selected)) != len(selected) or set(selected) - set(names):
        raise ValueError(f"Choose unique cameras from {names}")
    frames = {f["tick"]: f for f in trial["frames"]}
    hz = trial["control_hz"]
    steps = len(data["cameras"]) - 1
    if steps != max(frames):
        raise ValueError("Incomplete trajectory")
    ticks = sorted(set(camera_ticks(steps, hz, min(rate, hz))) | frames.keys())
    external = "observer" in trial
    if external:
        lenses = {"overview": trial["observer"]}
    else:
        lenses = {k: frames[0]["sensors"][k]["calibration"] for k in selected}
    meta = dict(cameras={k: resized(c, renderer.size) for k, c in lenses.items()}, frames=[])
    if external:
        meta["external"] = True
    for c in meta["cameras"].values():
        del c["camera_to_world_cv"]
    target = folder / f"{index:03}"
    target.mkdir()
    # Compress concurrently, while limiting the number of pending HD buffers.
    pending = deque()

    def finish():
        hashes, future = pending.popleft()
        hashes.append(future.result())

    for tick in ticks:
        pose = pose_at(data, tick)
        hashes = []
        for i, name in enumerate(selected):
            camera = data["cameras"][tick, names.index(name)]
            if tick in frames:
                recorded = (
                    lenses[name] if external else frames[tick]["sensors"][name]["calibration"]
                )
                if not np.array_equal(camera, recorded["camera_to_world_cv"]):
                    raise ValueError("Camera pose differs from policy capture")
            rgb = renderer.render(world, pose, dict(lenses[name], camera_to_world_cv=camera))
            pending.append((hashes, pool.submit(_write_png, target / f"{tick:06}-{i}.png", rgb)))
            if len(pending) >= 6:
                finish()
        meta["frames"].append(dict(tick=tick, sha256=hashes))
    while pending:
        finish()
    return meta


def render(
    output,
    *,
    demo_size=(1920, 1080),
    demo_rate=30,
    samples=2,
    views=None,
    trial=None,
    name="studio",
):
    """Publish a separate RGB track bound to an immutable policy manifest."""
    from robographics.profiles import DemoRenderer

    root = Path(output).resolve()
    raw = local_file(root, "manifest.json").read_bytes()
    capture = json.loads(raw)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name):
        raise ValueError("Expected an alphanumeric demo name with optional - or _")
    folder = root / "demo" / name
    if folder.parent.is_symlink() or folder.exists():
        raise ValueError("Choose a fresh demo name")
    if type(demo_rate) is not int or demo_rate <= 0:
        raise ValueError("Expected a positive demo rate")
    extra = {}
    if (root / "motion").exists():
        motion = json.loads(local_file(root, "motion/manifest.json").read_bytes())
        if (
            motion["format"] != "roboscenario.motion/1"
            or motion["capture_sha256"] != sha256(raw).hexdigest()
        ):
            raise ValueError("Motion belongs to a different capture")
        extra = motion["trials"]
    selected = {i: t for i, t in enumerate(capture["trials"]) if (trial is None or trial == i)}
    if not selected or any(
        "trajectory_sha256" not in t and str(i) not in extra for i, t in selected.items()
    ):
        raise ValueError(
            "Missing trial or motion. Run sensors prepare with the original source first"
        )
    renderer = DemoRenderer(demo_size, samples)
    folder.parent.mkdir(exist_ok=True)
    doc = dict(
        format=FORMAT,
        capture_sha256=sha256(raw).hexdigest(),
        rate=demo_rate,
        samples=samples,
        trials={},
    )
    with (
        TemporaryDirectory(dir=folder.parent, prefix=".render-") as temp,
        ThreadPoolExecutor(4) as pool,
    ):
        for index, t in selected.items():
            location = root
            if "trajectory_sha256" not in t:
                entry = extra[str(index)]
                if set(entry) - {"trajectory_sha256", "observer", "instances"}:
                    raise ValueError("Unexpected motion fields")
                t = {**t, **entry}
                location = root / "motion"
            doc["trials"][index] = _render_trial(
                location, Path(temp), t, index, renderer, demo_rate, views, pool
            )
        with (Path(temp) / "manifest.json").open("x") as stream:
            json.dump(doc, stream, allow_nan=False)
        Path(temp).rename(folder)
    return dict(
        path=str(folder),
        size=renderer.size,
        frames=sum(len(t["frames"]) for t in doc["trials"].values()),
    )
