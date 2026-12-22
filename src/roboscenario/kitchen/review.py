"""Generate optional monitor views from saved motion, separate from policy observations."""

import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ..room_rgbd_capture import local_file
from ..sensor_demo import load_trajectory, pose_at

SIZE = (1920, 1080)
SAMPLES = 4
VIEWS = ("room", "onboard", "front", "wrist")
FORMAT = "roboscenario.kitchen-hd/1"


def _lens(parent, eye, target, fovy):
    from robophysics.camera import Pinhole

    lens = Pinhole(*SIZE, eye, target, up=(0, 0, 1), fovy=fovy).calibration(parent)
    lens["far_clip_m"] = 100.0
    return lens


def _mount(world, base):
    # Find the lift plate in the neutral, mesh-grouped WorldBatch. Its index
    # stays fixed while the plate translates with the recorded torso.
    (plate,) = [p for p in base.asset.parts if p.name == "mount_plate"]
    neutral = base.root.copy()
    neutral[:3, 3] = (base.root @ np.r_[plate.center, 1])[:3]
    (index,) = np.flatnonzero(
        np.all(np.isclose(world.transforms(), neutral, atol=1e-6), axis=(1, 2))
    )
    return index


def _timeline(trial):
    from .monitor import MAX_PAIRS

    frames = trial["frames"]
    if (
        trial["control_hz"] != 250
        or not 1 < len(frames) <= MAX_PAIRS + 1
        or any(f["tick"] != 25 * i or f["time_s"] != i / 10 for i, f in enumerate(frames))
    ):
        raise ValueError("Expected a 10 Hz kitchen timeline")
    return frames


def _capture(folder):
    raw = local_file(folder, "sensors/manifest.json").read_bytes()
    doc = json.loads(raw)
    source = local_file(folder, "source/manifest.json").read_bytes()
    if doc["source_sha256"] != sha256(source).hexdigest():
        raise ValueError("Kitchen recording changed")
    (trial,) = doc["trials"]
    return trial, sha256(raw).hexdigest()


def render(folder):
    """Publish a whole episode atomically. Existing complete tracks can be reused."""
    from PIL import Image
    from robographics.profiles import DemoRenderer, resized

    folder = Path(folder)
    dest = folder / "hd"
    if dest.exists():
        return len(metadata(folder)["frames"])
    trial, digest = _capture(folder)
    frames = _timeline(trial)
    world, places, names, data = load_trajectory(folder / "sensors", trial, 0)
    if len(data["cameras"]) != frames[-1]["tick"] + 1:
        raise ValueError("Incomplete kitchen motion")
    (base,) = [p for p in places if p.name == trial["instance"]]
    plate = _mount(world, base)
    # The room camera stays fixed in world coordinates.
    room = _lens(base.root, (-1.70, 1.46, 2.45), (0.54, 0.11, 0.74), 54)
    if trial.get("outcome", {}).get("storage"):
        # Look along the aisle from the stove side, clear of the open leaf.
        room = _lens(np.eye(4), (2.83, -0.04, 2.55), (1.09, 0.55, 0.76), 54)
    elif "door_deg" in trial.get("outcome", {}):
        room = _lens(np.eye(4), (0.03, -0.56, 1.86), (-1.88, 0.89, 0.92), 54)
    renderer = DemoRenderer(SIZE, SAMPLES)
    output = dict(
        format=FORMAT, capture_sha256=digest, samples=SAMPLES, views=VIEWS, size=SIZE, frames=[]
    )
    with TemporaryDirectory(dir=folder, prefix=".hd-") as tmp:
        target = Path(tmp) / "hd"
        target.mkdir()
        for frame in frames:
            tick = frame["tick"]
            pose = pose_at(data, tick)
            cameras = dict(
                room=room,
                onboard=_lens(pose[plate], (-0.16, -0.11, 0.52), (0, -0.49, 0.136), 62),
            )
            for key in ("front", "wrist"):
                cal = frame["sensors"][key]["calibration"]
                if not np.array_equal(
                    data["cameras"][tick, names.index(key)], cal["camera_to_world_cv"]
                ):
                    raise ValueError("Camera pose changed")
                cameras[key] = resized(cal, SIZE)
            hashes = {}
            for key, lens in cameras.items():
                rgb = renderer.render(world, pose, lens)
                path = target / f"{tick:06}-{key}.jpg"
                Image.fromarray(rgb).save(path, quality=95, subsampling=0)
                hashes[key] = sha256(path.read_bytes()).hexdigest()
            output["frames"].append(dict(tick=tick, cameras=cameras, sha256=hashes))
        if _capture(folder)[1] != digest:
            raise ValueError("Kitchen capture changed during render")
        (target / "manifest.json").write_text(json.dumps(output, allow_nan=False) + "\n")
        target.rename(dest)
    return len(frames)


def metadata(folder):
    trial, digest = _capture(folder)
    doc = json.loads(local_file(folder, "hd/manifest.json").read_bytes())
    if (
        doc["format"] != FORMAT
        or doc["capture_sha256"] != digest
        or doc["views"] != list(VIEWS)
        or doc["size"] != list(SIZE)
        or [f["tick"] for f in doc["frames"]] != [f["tick"] for f in _timeline(trial)]
    ):
        raise ValueError("Mismatched kitchen HD track")
    return doc


def _jpeg(folder, item, view):
    path = local_file(folder, f"hd/{item['tick']:06}-{view}.jpg")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != item["sha256"][view] or not raw.startswith(b"\xff\xd8"):
        raise ValueError("Changed kitchen HD frame")
    return raw


def image(folder, frame, view):
    if view not in (*VIEWS, "grid") or frame < 0:
        raise ValueError("Unknown camera or frame")
    frames = metadata(folder)["frames"]
    if frame >= len(frames):
        raise ValueError("Unknown camera frame")
    item = frames[frame]
    if view != "grid":
        return _jpeg(folder, item, view)

    # One request per tick over the SSH tunnel. Decode the four verified
    # originals at half resolution and publish only a complete, aligned grid.
    from PIL import Image

    width, height = SIZE[0] // 2, SIZE[1] // 2
    grid = Image.new("RGB", SIZE)
    for i, camera in enumerate(VIEWS):
        with Image.open(BytesIO(_jpeg(folder, item, camera))) as tile:
            if tile.size != SIZE:
                raise ValueError("Unexpected camera dimensions")
            tile.draft("RGB", (width, height))
            grid.paste(tile, ((i % 2) * width, (i // 2) * height))
    out = BytesIO()
    grid.save(out, format="JPEG", quality=88)
    return out.getvalue()


def render_batch(root):
    from .batch import name
    from .dataset import eligible

    count = frames = 0
    for row in eligible(root):
        folder = root / name(row)
        if folder.is_symlink() or (folder / "sensors").is_symlink():
            raise ValueError("Invalid kitchen attempt")
        frames += render(folder)
        count += 1
        print(name(row), "HD ready", flush=True)
    return dict(episodes=count, views=list(VIEWS), images=frames * len(VIEWS))
