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


def save_thumbnail(root, trial):
    """Render the recorded start pose once, independently of the two policy cameras."""
    from PIL import Image
    from robographics.profiles import DemoRenderer
    from robophysics.camera import Pinhole

    from ..sensor_demo import load_trajectory

    world, places, _, motion = load_trajectory(root, trial, 0)
    size = (1536, 864)
    calibration = room_view(places, size)
    if calibration is None:
        camera = Pinhole(*size, (4.1, -6.3, 4.35), (0, 0, 0.28), up=(0, 0, 1), fovy=45)
        calibration = camera.calibration()
        calibration["far_clip_m"] = 100.0
    rgb = DemoRenderer(size, samples=1).render(world, motion["initial"], calibration)
    rgb[~rgb.any(axis=-1)] = (232, 239, 242)
    image = Image.fromarray(rgb).resize((768, 432), Image.Resampling.LANCZOS)
    image.save(root / "kitchen.jpg", quality=89)
