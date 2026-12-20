"""Re-render calibrated RGB from saved scene motion, without a physics replay."""

import json
import re
import struct
import zlib
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from robophysics.camera import camera_ticks

from .room_rgbd_capture import local_file

FORMAT = "roboscenario.demo/1"


def trajectory(rig, steps):
    """Snapshot every native tick. Store only transforms differing from reset."""
    from robographics import WorldBatch

    scene = rig.view.scene
    world = WorldBatch([scene])
    layout = dict(
        places=[(p.name, p.asset.dumps(), p.center, p.yaw) for p in rig.source.places],
        light=asdict(scene.light),
        cameras=list(rig.views),
    )
    offsets, indices, changes, cameras = [0], [], [], []
    for tick in range(steps + 1):
        parents, _ = rig.scene.pose(tick, rig.view)
        cal = rig.calibrations(parents)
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


def _render_trial(root, folder, trial, index, renderer, rate, views):

    import roboassets as ra
    import robographics as rg
    from robographics.profiles import resized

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
    scene = ra.Visuals(places, label_resolution=0, light=rg.Light(**layout["light"]))
    world = rg.WorldBatch([scene.scene])
    if scene.labels != trial["instances"] or world.transforms().shape != data["initial"].shape:
        raise ValueError("Incompatible visual scene layout")
    names = layout["cameras"]
    selected = names if views is None else views
    if not selected or len(set(selected)) != len(selected) or set(selected) - set(names):
        raise ValueError(f"Choose unique cameras from {names}")
    frames = {f["tick"]: f for f in trial["frames"]}
    hz = trial["control_hz"]
    steps = len(data["cameras"]) - 1
    if steps != max(frames):
        raise ValueError("Incomplete trajectory")
    ticks = sorted(set(camera_ticks(steps, hz, min(rate, hz))) | frames.keys())
    lenses = {k: frames[0]["sensors"][k]["calibration"] for k in selected}
    meta = dict(cameras={k: resized(c, renderer.size) for k, c in lenses.items()}, frames=[])
    for c in meta["cameras"].values():
        del c["camera_to_world_cv"]
    target = folder / f"{index:03}"
    target.mkdir()
    for tick in ticks:
        clip = slice(*data["offsets"][tick : tick + 2])
        pose = data["initial"].copy()
        pose[data["indices"][clip]] = data["changes"][clip]
        hashes = []
        for i, name in enumerate(selected):
            camera = data["cameras"][tick, names.index(name)]
            if tick in frames and not np.array_equal(
                camera, frames[tick]["sensors"][name]["calibration"]["camera_to_world_cv"]
            ):
                raise ValueError("Camera pose differs from policy capture")
            rgb = renderer.render(world, pose, dict(lenses[name], camera_to_world_cv=camera))
            png = _png(rgb)
            with (target / f"{tick:06}-{i}.png").open("xb") as stream:
                stream.write(png)
            hashes.append(sha256(png).hexdigest())
        meta["frames"].append(dict(tick=tick, sha256=hashes))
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
    selected = {
        i: t
        for i, t in enumerate(capture["trials"])
        if (trial is None or trial == i) and "trajectory_sha256" in t
    }
    if not selected:
        raise ValueError("Select a valid trial with a recorded camera trajectory")
    renderer = DemoRenderer(demo_size, samples)
    folder.mkdir(parents=True)
    doc = dict(
        format=FORMAT,
        capture_sha256=sha256(raw).hexdigest(),
        rate=demo_rate,
        samples=samples,
        trials={},
    )
    for index, t in selected.items():
        doc["trials"][index] = _render_trial(root, folder, t, index, renderer, demo_rate, views)
    with (folder / "manifest.json").open("x") as stream:
        json.dump(doc, stream, allow_nan=False)
    return dict(
        path=str(folder),
        size=renderer.size,
        frames=sum(len(t["frames"]) for t in doc["trials"].values()),
    )
