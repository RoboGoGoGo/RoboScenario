"""Cameras specified in the robot base and wrist frames, shared across goals."""

import json

import numpy as np

from ..room_rgbd_capture import local_file


def capture(source, output, *, episode=None):
    import roboassets as ra

    from ..sensor_capture import capture as record

    info = json.loads(local_file(source, "manifest.json").read_bytes())
    base = next(p for p in ra.place_environment(info["room"]) if p.asset.name == info["robot"])

    return record(
        source,
        output,
        rate=10,
        select=["front", "wrist"],
        extra=mounts(
            base,
            info.get("parked_center_m"),
            refrigerated="door_deg" in info["outcome"],
            refrigerator=info.get("refrigerator"),
            mobile=info["physics"]["base"] == "differential_drive",
        ),
        policy_size=[224, 160],
        _episode=episode,
    )


def mounts(base, center, *, mobile=False, refrigerated=False, refrigerator=None):
    # Put the front camera across the aisle from the swinging door so
    # the gripper and carton remain visible during the extraction.
    eye_x = -0.55
    if refrigerated and refrigerator:
        import roboassets as ra

        from .fridge import opening

        model = ra.load(refrigerator)
        eye_x = 0.55 * model.joints[opening(refrigerator)].axis[2]

    def point(x, y, z):
        return (np.asarray(center) + base.root[:3, :3] @ [x, y, z]).tolist()

    return [
        dict(
            kind="rgbd",
            name="front",
            site="base",
            on_link=True,
            eye_m=[eye_x, -0.075, 1.47] if refrigerated else [-0.44, -0.075, 1.52],
            target_m=[0, -0.52, 1.02],
            up=[0, 0, 1],
            fovy_deg=56,
        )
        if mobile
        else dict(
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
    """Require a visible target throughout and all active objects at the start."""
    if item == "milk_carton" and "opened" in trial["outcome"]["events"]:
        # A closed refrigerator occludes its contents. Require the appliance until
        # opening and the carton from opening through placement.
        opened = trial["outcome"]["events"]["opened"]
        return all(
            max(
                v["visible_pixels"].get("refrigerator" if f["tick"] < opened else item, 0)
                for v in f["sensors"].values()
            )
            >= 8
            for f in trial["frames"]
        )
    targets = [p["item"] for p in trial.get("outcome", {}).get("placements", [])] or [item]
    targets = trial.get("outcome", {}).get("targets", targets)
    if any(trial["frames_without_coverage"].get(name) != 0 for name in targets):
        return False
    first = trial["frames"][0]
    return all(
        max(view["visible_pixels"][name] for view in first["sensors"].values()) >= 8
        for name in items
    )
