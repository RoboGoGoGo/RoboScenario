"""Pickup camera coverage and robot-relative Room framing for replays and cards."""

POLICY_CAMERAS = ("onboard", "wrist")


def covered(trial, item, items):
    if not trial["outcome"]["passed"] or trial["frames_without_coverage"].get(item) != 0:
        return False
    first = trial["frames"][0]
    return all(
        max(view["visible_pixels"][name] for view in first["sensors"].values()) >= 8
        for name in items
    )


def room_view(places, size):
    """Frame the robot and the worktop together, independent of the room size."""
    import numpy as np
    from robophysics.camera import Pinhole

    base = next(p for p in places if p.name == "mobile_panda")
    # Check sightlines to the chassis, gripper and both ends of the working
    # area. A wall or tall appliance can block one side of the aisle.
    focus = np.array([[0, 0, 0.4], [0, 0, 1.35], [-0.2, -0.53, 1], [0.2, -0.53, 1]])
    focus = focus @ base.root[:3, :3].T + base.center
    obstacles = []
    for place in places:
        if place.name == base.name:
            continue
        if place.name == "kitchen_shell":
            for part in place.asset.parts:
                mid = (place.root @ [*part.center, 1])[:3]
                half = abs(place.root[:3, :3]) @ part.half
                obstacles.append((mid - half, mid + half))
        elif place.bounds[1, 2] > 1.0:
            obstacles.append(place.bounds)

    def blocked(eye):
        origin = (base.root @ [*eye, 1])[:3]
        rays = np.linspace(origin, focus, 80, endpoint=False)
        return sum(
            ((rays >= lo) & (rays <= hi)).all(axis=2).any(axis=0).sum() for lo, hi in obstacles
        )

    side = 1 if base.root[0, 1] > 0.5 else -1
    eyes = [
        (sign * x, y, z)
        for x, y, z in ((1.78, 0.95, 2.34), (1.32, 1.14, 2.58), (0.85, 0.85, 2.85))
        for sign in (side, -side)
    ]
    eye = min(eyes, key=blocked)
    target = (-np.copysign(0.12, eye[0]), -0.24, 0.77)
    camera = Pinhole(*size, eye, target, up=(0, 0, 1), fovy=50)
    lens = camera.calibration(base.root)
    lens["far_clip_m"] = 100.0
    return lens


def room_frame(renderer, world, pose, lens):
    """Fill the open sides of the kitchen with the gallery background."""
    from PIL import Image

    rgb = renderer.render(world, pose, lens)
    rgb[~rgb.any(axis=-1)] = (232, 239, 242)
    return Image.fromarray(rgb)


def save_thumbnail(root, trial):
    """Use the same close-up as animated cards when motion is disabled."""
    from PIL import Image
    from robographics.profiles import DemoRenderer

    from ..sensor_demo import load_trajectory

    world, places, _, motion = load_trajectory(root, trial, 0)
    size = (1536, 864)
    lens = room_view(places, size)
    image = room_frame(DemoRenderer(size, samples=1), world, motion["initial"], lens)
    image.resize((768, 432), Image.Resampling.LANCZOS).save(root / "kitchen.jpg", quality=89)
