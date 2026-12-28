"""Torso and wrist RGB-D cameras for pickups, independent of target position."""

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
    """Fit the open side of a generated kitchen inside a 16:9 camera."""
    from itertools import product

    import numpy as np
    from robophysics.camera import Pinhole

    shell = next((p for p in places if p.name == "kitchen_shell"), None)
    if shell is None:
        return None
    low, high = shell.bounds
    center = (low + high) / 2
    # Only the back and left walls reach the top. The two open edges
    # are at floor level. Fit the projected silhouette with a small margin.
    corners = np.array(list(product(*zip(low, high, strict=True))))
    corners = corners[~np.all(corners == (high[0], low[1], high[2]), axis=1)] - center

    def fit(direction):
        direction = np.asarray(direction) / np.linalg.norm(direction)
        right = np.cross([0, 0, 1], direction)
        right /= np.linalg.norm(right)
        up = np.cross(direction, right)
        height = np.maximum(abs(corners @ up), abs(corners @ right) * size[1] / size[0])
        distance = max(corners @ direction + 1.04 * height / np.tan(np.deg2rad(24)))
        return center + direction * distance

    eye = fit([0.38, -1.0, 0.88])
    robot = next((p for p in places if p.name == "mobile_panda"), None)
    if robot is not None:
        # A refrigerator at the end of a peninsula can hide the entire arm.
        sightline = np.linspace(np.asarray(robot.center) + [0, 0, 0.8], eye, 100)
        for place in places:
            if place.asset.name.startswith("refrigerator"):
                lo, hi = place.bounds
                if ((sightline >= lo) & (sightline <= hi)).all(axis=1).any():
                    eye = fit([0.12, -1.0, 1.70])
                    break
    lens = Pinhole(*size, eye, center, up=(0, 0, 1), fovy=48).calibration()
    lens["far_clip_m"] = 100.0
    return lens


def gallery_view(places, size):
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


def gallery_frame(renderer, world, pose, lens):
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
    lens = gallery_view(places, size)
    image = gallery_frame(DemoRenderer(size, samples=1), world, motion["initial"], lens)
    image.resize((768, 432), Image.Resampling.LANCZOS).save(root / "kitchen.jpg", quality=89)
