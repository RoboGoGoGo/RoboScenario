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
            storage=info.get("storage"),
            mobile=info["physics"]["base"] == "differential_drive",
        ),
        policy_size=[224, 160],
        _episode=episode,
    )


def mounts(base, center, *, mobile=False, refrigerated=False, refrigerator=None, storage=None):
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
            eye_m=[-0.44, -0.075, 1.29]
            if storage
            else [eye_x, -0.075, 1.47]
            if refrigerated
            else [-0.44, -0.075, 1.52],
            target_m=[0, -0.57, 0.85] if storage else [0, -0.52, 1.02],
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
    """Check policy visibility for the objects required in each phase."""
    if trial["outcome"].get("passed") is False:
        return False
    events = trial["outcome"]["events"]
    if trial["outcome"].get("storage") or trial["outcome"].get("activity"):
        # The camera faces away from the destination before the turn. Require
        # a view of the selected object from grasp through supported release.
        def visible_during(name, start, end):
            frames = [frame for frame in trial["frames"] if start <= frame["tick"] <= end]
            return bool(frames) and all(
                max(v["visible_pixels"].get(name, 0) for v in frame["sensors"].values()) >= 8
                for frame in frames
            )

        if "drawer_open" in events and not visible_during(
            "drawers", events["handle"], events["drawer_open"]
        ):
            return False
        activity = trial["outcome"].get("activity")
        if activity and trial["outcome"].get("storage"):
            second = next(n for n in items if n != item)
            pickups = (
                (item, second, second, item)
                if activity.startswith(("organize_", "rearrange_", "reset_"))
                else (item, second)
            )
            return all(
                visible_during(name, events[f"trip_{j}_lift"] - 100, events[f"trip_{j}_settled"])
                for j, name in enumerate(pickups, 1)
            )
        if activity:
            from .fruit_bowl import MEALS

            return (
                activity in MEALS
                and visible_during("refrigerator", events["handle"], events["opened"])
                and all(
                    visible_during(name, events[name + "_lift"] - 100, events[name + "_settled"])
                    and (
                        name == "milk_carton"
                        or visible_during(
                            "bowl", events[name + "_arrived"], events[name + "_settled"]
                        )
                    )
                    for name in MEALS[activity]
                )
                and visible_during("refrigerator", events["regrasp"], events["closed"])
            )
        return visible_during(item, events["lift"] - 100, events["settled"])
    if "back_lift" in events or "out_lift" in events:
        # The two work surfaces face opposite directions. Check the outgoing
        # object up to release and the returning one from island pickup onward.
        def visible(frame, name):
            return max(v["visible_pixels"].get(name, 0) for v in frame["sensors"].values()) >= 8

        if not visible(trial["frames"][0], items[0]):
            return False
        for frame in trial["frames"]:
            tick = frame["tick"]
            if "out_lift" in events and (
                "back_lift" not in events or tick <= events["out_settled"]
            ):
                if not visible(frame, items[0]):
                    return False
            if "back_lift" in events and tick >= events.get("at_island", events.get("out_settled")):
                if not visible(frame, items[1]):
                    return False
        return True
    if "opened" in events:
        # A closed refrigerator occludes its contents. Require the appliance until
        # opening and the requested item from opening through placement.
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
