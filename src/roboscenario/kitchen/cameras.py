"""Fixed front and wrist RGB-D cameras for all pickups."""

import numpy as np


def mounts(base, center):
    def point(x, y, z):
        return (np.asarray(center) + base.root[:3, :3] @ [x, y, z]).tolist()

    return [
        dict(
            kind="rgbd",
            instance="@world",
            name="front",
            site="world",
            eye_m=point(-0.78, -0.03, 1.42),
            target_m=point(0, -0.52, 1.02),
            up=[0, 0, 1],
            fovy_deg=40,
        ),
        dict(
            kind="rgbd",
            name="wrist",
            site="wrist",
            eye_m=[0, 0.085, 0.01],
            target_m=[0, 0, -0.11],
            up=[0, -1, 0],
            fovy_deg=85,
        ),
    ]


def covered(trial, item, items):
    if not trial["outcome"]["passed"] or trial["frames_without_coverage"].get(item) != 0:
        return False
    first = trial["frames"][0]
    return all(
        max(view["visible_pixels"][name] for view in first["sensors"].values()) >= 8
        for name in items
    )


def save_thumbnail(root, trial):
    """Render the recorded start pose once, independently of the two policy cameras."""
    from PIL import Image
    from robographics.profiles import DemoRenderer
    from robophysics.camera import Pinhole

    from ..sensor_demo import load_trajectory

    world, _, _, motion = load_trajectory(root, trial, 0)
    # Look through the two open sides of all three layouts. Supersample the
    # silhouette against the gallery background as well as the room interior.
    size = (1536, 864)
    camera = Pinhole(*size, (4.1, -6.3, 4.35), (0, 0, 0.28), up=(0, 0, 1), fovy=45)
    calibration = camera.calibration()
    calibration["far_clip_m"] = 100.0
    rgb = DemoRenderer(size, samples=1).render(world, motion["initial"], calibration)
    rgb[~rgb.any(axis=-1)] = (232, 239, 242)
    image = Image.fromarray(rgb).resize((768, 432), Image.Resampling.LANCZOS)
    image.save(root / "kitchen.jpg", quality=89)
