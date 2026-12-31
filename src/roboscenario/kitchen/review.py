"""Render kitchen replays from recorded poses without modifying the training data."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ..room_rgbd_capture import local_file
from ..sensor_demo import FORMAT, load_trajectory, pose_at
from .cameras import door_view_side, high_door, room_frame, room_view, route_views, transfer_view

SIZE = (1920, 1080)
SAMPLES = 1
VIEWS = ("room", "onboard", "front", "wrist")


def _lens(parent, eye, target, fovy):
    from robophysics.camera import Pinhole

    lens = Pinhole(*SIZE, eye, target, up=(0, 0, 1), fovy=fovy).calibration(parent)
    lens["far_clip_m"] = 100.0
    return lens


def _choice_front(root, world, data, trial, room):
    """Keep every alternative in view while the arm reaches, grasps and lifts."""
    from robographics import Renderer
    from robographics.profiles import resized
    from robographics.sensors import calibrated_camera

    size = (320, 180)
    renderer = Renderer(*size, quality="training")
    labels = trial["instances"]
    outcome = trial["outcome"]
    masks = [
        [v for k, v in labels.items() if k == name or k.startswith(name + ".")]
        for name in outcome["candidates"]
    ]
    grasp, end = outcome["step_ticks"]
    ticks = (0, grasp // 2, grasp, grasp + (end - grasp) // 3, end)
    poses = [pose_at(data, tick) for tick in ticks]
    forward = np.asarray(room["camera_to_world_cv"])[:3, 2]
    best, score = None, None
    # Look past either shoulder or down the short edge of the counter. A
    # cabinet or the approaching wrist can hide a neighbor at just one pose.
    for offset, y, z in (
        (0.36, 0.05, 1.35),
        (0.25, -0.10, 1.42),
        (0.32, 0.06, 1.47),
        (0.55, 0.10, 1.36),
        (0.36, -0.10, 1.48),
    ):
        for x in (-offset, offset):
            lens = _lens(root, (x, y, z), (0, -0.52, 1.02), 50)
            camera = calibrated_camera(resized(lens, size))
            least = size[0] * size[1]
            for pose in poses:
                frame = renderer.render_worlds(world, camera, transforms=pose)
                if np.mean(frame.depth < 0.05) > 0.1:
                    least = 0
                    break
                pixels = min(np.count_nonzero(np.isin(frame.instance, ids)) for ids in masks)
                least = min(least, pixels)
                if least < 16:
                    break
            if least < 16:
                continue
            distinct = forward @ np.asarray(lens["camera_to_world_cv"])[:3, 2] < np.cos(
                np.deg2rad(25)
            )
            rank = (distinct, least)
            if score is None or rank > score:
                best, score = lens, rank
    if best is None:
        raise ValueError("No clear front view of the choices during pickup")
    return best


def front_lens(root, world, pose, labels, items, places=(), destination=None, *, room=None):
    """Keep the original fixed view unless cabinetry or the arm hides the pickup."""
    from robographics import Renderer
    from robographics.profiles import resized
    from robographics.sensors import calibrated_camera

    size = (320, 180)
    renderer = Renderer(*size, quality="training")
    masks = [
        [v for k, v in labels.items() if k == item or k.startswith(item + ".")] for item in items
    ]
    drawer = any(".drawer_" in item or item.endswith((".rack", ".shelf")) for item in items)
    target = (-0.20, -0.50, 0.76) if drawer else (0, -0.52, 1.02)
    if any(item.endswith(".drawer_1") for item in items):
        target = (-0.20, -0.50, 0.50)
    side = door_view_side(places, items)
    if side:
        target = (0.25 * side, -0.48, 1.08 if high_door(items) else 0.71)
    best, score = None, (-1, -1)
    eyes = (
        (-0.78, -0.03, 1.42),
        (-0.55, -0.17, 1.53),
        (0.78, -0.03, 1.42),
        (0.55, -0.17, 1.53),
        (-0.42, -0.45, 1.68),
        (0.42, -0.45, 1.68),
    )
    fovy = 52 if side else 46 if drawer else 40
    direction, center = transfer_view(places, root, items, destination)
    if (
        center
        and not direction
        and destination in ("counter", "refrigerator_shelf", "freezer_shelf")
    ):
        if destination == "counter":
            masks = masks[:1]
        target, fovy = center, 46
        sign = np.sign(center[0])
        eyes = ((-sign * 0.81, 0.56, 1.75), (-sign * 0.5, 0.38, 1.86), *eyes)
    if direction:
        target = center
        if destination == "refrigerator_shelf":
            eyes = ((direction * 0.42, 0.08, 1.25), (direction * 0.54, 0.08, 1.43), *eyes)
        else:
            eyes = ((direction * 0.82, -0.24, 1.52), (direction * 0.64, 0.14, 1.38), *eyes)
        fovy = 54
    if "oven.door" in items and "mini_loaf_pan" in items:
        # Look into the open cavity from just beyond the robot shoulder.
        masks = [mask for name, mask in zip(items, masks, strict=True) if name == "oven.door"]
        eyes = ((direction * 0.62, 0.23, 1.27), (direction * 0.79, 0.27, 1.33), *eyes)
        side = 0
    if destination == "counter" and ("ramekin" in items or "porcelain_demitasse" in items):
        masks = masks[:1]
    if destination == "microwave" or ("microwave.door" in items and "ramekin" in items):
        eyes = ((direction * 0.50, -0.09, 1.51), (direction * 0.62, -0.02, 1.47), *eyes)
        side = 0
    if "dishwasher.door" in items and "dishwasher.rack" in items:
        # The rack starts behind the closed panel. Rank the sightlines
        # by the visible door and plate on the counter.
        masks = [mask for name, mask in zip(items, masks, strict=True) if name != "dishwasher.rack"]
        if destination == "counter":
            masks = masks[:1]  # The plate is still inside the closed machine.
        eyes = ((direction * 0.55, 0.26, 1.76), (direction * 0.74, 0.13, 1.72), *eyes)
        side = 0
    if "pot_lid" in items and "pot" in items:
        target = (0, -0.53, 1.06)
        eyes = ((-0.32, 0.05, 1.30), (0.32, 0.05, 1.30), *eyes)
        fovy = 41
    if room is not None and not center and not side and destination == "counter":
        # At the end of a worktop a tall cabinet may block one side.
        # Look down from the aisle before trying a position by the uppers.
        eyes = (*eyes[:4], (-0.49, 0.04, 1.96), (0.49, 0.04, 1.96), *eyes[4:])
    if side:
        eyes = [(-side * x, y, z) for x, y, z in eyes]
    lenses = [_lens(root, eye, target, fovy) for eye in eyes]
    if room is not None and not center:
        # A closer Room camera may now be beside the first Front position.
        # Try a different angle first, keeping nearby views as a fallback
        # when the other side of the counter is blocked.
        forward = np.asarray(room["camera_to_world_cv"])[:3, 2]
        limit = np.cos(np.deg2rad(25))
        lenses.sort(key=lambda c: forward @ np.asarray(c["camera_to_world_cv"])[:3, 2] > limit)
    for lens in lenses:
        camera = calibrated_camera(resized(lens, size))
        frame = renderer.render_worlds(world, camera, transforms=pose)
        if np.mean(frame.depth < 0.05) > 0.1:
            continue
        pixels = [np.isin(frame.instance, ids).sum() for ids in masks]
        # A closed lid can hide every food item from every angle. Break
        # ties by how many other targets are visible, retaining the first
        # wide view when a closer one only makes the same objects larger.
        visible = min(pixels), sum(count >= 8 for count in pixels)
        if visible > score:
            best, score = lens, visible
        if score[0] >= 8:
            break
    if best is None:
        raise ValueError("All front camera positions are obstructed")
    return best


def onboard_lens(plate):
    """Rigid head-height mount with the working arm entering from the right."""
    from roboassets.robots import load_robot

    camera = next(m for m in load_robot("mobile_panda").asset.sensors if m.name == "onboard")
    return _lens(plate, camera.eye_m, camera.target_m, camera.fovy_deg)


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
    """Use the actual Room frames for the animated close-up on the gallery card."""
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


def save_videos(track):
    """Encode the original presentation frames without resimulating a pickup."""
    from imageio_ffmpeg import get_ffmpeg_exe

    raw = local_file(track, "manifest.json").read_bytes()
    doc = json.loads(raw)
    trial = doc["trials"]["0"]
    if list(trial["cameras"]) != list(VIEWS) or doc["encoding"] != "jpg":
        raise ValueError("Expected four kitchen JPEG views")
    with TemporaryDirectory(dir=track, prefix=".video-") as tmp:
        hashes = {}
        for i, name in enumerate(VIEWS):
            frames = []
            for frame in trial["frames"]:
                data = local_file(track, f"000/{frame['tick']:06}-{i}.jpg").read_bytes()
                if sha256(data).hexdigest() != frame["sha256"][i]:
                    raise ValueError("Kitchen frame checksum mismatch")
                frames.append(data)
            output = Path(tmp) / f"{name}.mp4"
            subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-xerror",
                    "-f",
                    "mjpeg",
                    "-framerate",
                    str(doc["rate"]),
                    "-threads",
                    "2",
                    "-i",
                    "pipe:0",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "3",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "16",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(output),
                ],
                input=b"".join(frames),
                check=True,
            )
            hashes[name] = sha256(output.read_bytes()).hexdigest()
        index = dict(demo_sha256=sha256(raw).hexdigest(), videos=hashes)
        (Path(tmp) / "index.json").write_text(json.dumps(index))
        Path(tmp).rename(track / "video")


def chassis_pose(root, home, current):
    """Recover chassis motion from the calibrated head camera, removing torso lift."""
    pose = current @ np.linalg.solve(home, root)
    pose[2, 3] = root[2, 3]
    return pose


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
    follow = bool(trial["outcome"].get("route"))
    if follow:
        head = data["cameras"][:, names.index("onboard")]
        microwave_side = 0
        dishwasher = None
        route = trial["outcome"]["route"]
        if "microwave.door" in trial["outcome"]["step_targets"]:
            microwave_side = door_view_side(places, ("microwave.door",))
        elif (
            len(route) > 1
            and route[-1]["action"] == "wash_dinner_plate"
            and route[-2]["action"] == "drive"
        ):
            parked = chassis_pose(base.root, head[0], head[-1])
            unit = next(p for p in places if p.name == "dishwasher")
            lateral = (unit.center - parked[:3, 3]) @ parked[:3, 0]
            dishwasher = (1 if lateral > 0 else -1, route[-2])
    else:
        if set(names) not in ({"onboard", "wrist"}, {"front", "wrist"}):
            raise ValueError("Unexpected pickup camera pair")
        room = room_view(
            places,
            SIZE,
            items=trial["frames_without_coverage"],
            destination=trial["outcome"].get("destination"),
            frames=trial["frames"],
        )
        if "onboard" in names and trial["outcome"].get("candidates") and trial["outcome"]["passed"]:
            plate = None
            front = _choice_front(base.root, world, data, trial, room)
        elif "onboard" in names:
            plate = None
            front = front_lens(
                base.root,
                world,
                data["initial"],
                trial["instances"],
                trial["frames_without_coverage"],
                places,
                trial["outcome"].get("destination"),
                room=room,
            )
        else:
            plate = _mount(world, base)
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
            if follow:
                cameras = route_views(
                    SIZE,
                    chassis_pose(base.root, head[0], head[tick]),
                    microwave_side=microwave_side,
                    dishwasher=dishwasher,
                    tick=tick,
                )
            elif plate is None:
                cameras = {"room": room, "front": front}
            else:
                cameras = {"room": room, "onboard": onboard_lens(pose[plate])}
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
                if name == "room":
                    image = room_frame(renderer, world, pose, cameras[name])
                else:
                    image = Image.fromarray(renderer.render(world, pose, cameras[name]))
                path = target / f"{tick:06}-{i}.jpg"
                image.save(path, quality=94, subsampling=0)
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
        save_videos(Path(temp))
        Path(temp).rename(dest)
    return len(track["frames"])
