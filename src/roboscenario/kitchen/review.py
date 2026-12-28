"""Render kitchen replays from recorded poses without modifying the training data."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ..room_rgbd_capture import local_file
from ..sensor_demo import FORMAT, load_trajectory, pose_at
from .cameras import ONBOARD_EYE, ONBOARD_FOV, ONBOARD_TARGET

SIZE = (1920, 1080)
SAMPLES = 1
VIEWS = ("room", "onboard", "front", "wrist")


def _lens(parent, eye, target, fovy):
    from robophysics.camera import Pinhole

    lens = Pinhole(*SIZE, eye, target, up=(0, 0, 1), fovy=fovy).calibration(parent)
    lens["far_clip_m"] = 100.0
    return lens


def onboard_lens(plate):
    """Rigid head-height mount with the working arm entering from the right."""
    return _lens(plate, ONBOARD_EYE, ONBOARD_TARGET, ONBOARD_FOV)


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


def save_preview(track, frames):
    """Encode the room view at the recorded cadence for inline gallery playback."""
    from PIL import Image

    images = []
    for frame in frames:
        with Image.open(track / "000" / f"{frame['tick']:06}-0.jpg") as image:
            image.draft("RGB", (640, 360))
            images.append(image.resize((640, 360), Image.Resampling.LANCZOS))
    images[0].save(
        track / "preview.webp",
        save_all=True,
        append_images=images[1:],
        duration=100,
        loop=0,
        quality=84,
        method=3,
    )


def render(folder):
    """Add four synchronized views to a pickup without changing its VLA inputs."""
    from PIL import Image
    from robographics.profiles import DemoRenderer, resized

    root = Path(folder).resolve()
    raw = local_file(root, "manifest.json").read_bytes()
    capture = json.loads(raw)
    (trial,) = capture["trials"]
    world, places, names, data = load_trajectory(root, trial, 0)
    (base,) = [p for p in places if p.name == trial["instance"]]
    # Earlier episodes recorded the fixed front camera instead of the head mount.
    # Always use the saved calibration for the policy pair.
    if set(names) == {"onboard", "wrist"}:
        plate = None
        front = _lens(base.root, (-0.78, -0.03, 1.42), (0, -0.52, 1.02), 40)
    elif set(names) == {"front", "wrist"}:
        plate = _mount(world, base)
    else:
        raise ValueError("Unexpected pickup camera pair")
    # Face the furnished walls from the open side of each kitchen.
    direction = 1 if base.root[0, 1] > 0.5 else -1
    room = _lens(base.root, (1.48 * direction, 1.50, 2.30), (-0.23 * direction, -0.13, 0.78), 50)
    renderer = DemoRenderer(SIZE, SAMPLES)
    track = dict(inspection=[k for k in VIEWS if k not in names], frames=[])
    doc = dict(
        format=FORMAT,
        capture_sha256=sha256(raw).hexdigest(),
        encoding="jpg",
        rate=capture["config"]["rate"],
        samples=SAMPLES,
        trials={"0": track},
    )
    dest = root / "demo" / "kitchen"
    dest.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".render-") as temp:
        target = Path(temp) / "000"
        target.mkdir()
        for frame in trial["frames"]:
            tick = frame["tick"]
            pose = pose_at(data, tick)
            cameras = {"room": room}
            if plate is None:
                cameras["front"] = front
            else:
                cameras["onboard"] = onboard_lens(pose[plate])
            for name in names:
                cal = frame["sensors"][name]["calibration"]
                if not np.array_equal(
                    data["cameras"][tick, names.index(name)], cal["camera_to_world_cv"]
                ):
                    raise ValueError("Camera pose differs from policy capture")
                cameras[name] = resized(cal, SIZE)
            if not track["frames"]:
                track["cameras"] = {k: cameras[k] for k in VIEWS}
            hashes = []
            for i, name in enumerate(VIEWS):
                rgb = renderer.render(world, pose, cameras[name])
                path = target / f"{tick:06}-{i}.jpg"
                Image.fromarray(rgb).save(path, quality=94, subsampling=0)
                hashes.append(sha256(path.read_bytes()).hexdigest())
            track["frames"].append(
                dict(
                    tick=tick,
                    sha256=hashes,
                    poses={k: c["camera_to_world_cv"] for k, c in cameras.items()},
                )
            )
        if local_file(root, "manifest.json").read_bytes() != raw:
            raise ValueError("Pickup changed during render")
        (Path(temp) / "manifest.json").write_text(json.dumps(doc, allow_nan=False))
        save_preview(Path(temp), track["frames"])
        Path(temp).rename(dest)
    return len(track["frames"])
