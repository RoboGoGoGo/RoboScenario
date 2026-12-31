"""Pickup camera coverage and robot-relative Room framing for replays and cards."""

from ..tasks import COLD_STORAGE
from .covered_jobs import CONCEALED
from .goals import step_metadata

POLICY_CAMERAS = ("onboard", "wrist")
POLICY_OVERSCAN_PX = 64


def placement_ticks(outcome):
    """Select the actual release checkpoints, including dry transfers between rinses."""
    names = outcome["workpieces"]
    ticks = outcome["step_ticks"]
    events = outcome.get("events", {})
    actions = [events.get("process_" + n) for n in names]
    if not any(actions):
        width, extra = divmod(len(ticks), len(names))
        return ticks[width - 1 :: width] if not extra and width >= 2 else ()
    ends = []
    i = 0
    for action in actions:
        inner = action["ticks"] if action is not None else []
        if ticks[i + 1 : i + 1 + len(inner)] != inner:
            return ()
        i += 2 + len(inner)
        if i > len(ticks):
            return ()
        ends.append(ticks[i - 1])
    return ends if i == len(ticks) else ()


def covered(trial, item, items):
    outcome = trial["outcome"]
    if not outcome["passed"]:
        return False
    if "candidates" in outcome:
        # The initial onboard frame must contain the entire choice at once.
        # A wrist close-up after committing to a grasp is too late.
        choices = outcome["candidates"]
        if (
            not trial["frames"]
            or not isinstance(choices, (list, tuple))
            or len(choices) != 3
            or not all(isinstance(name, str) for name in choices)
            or len(set(choices)) != 3
            or item not in choices
        ):
            return False
        initial = trial["frames"][0]["sensors"].get("onboard", {}).get("visible_pixels", {})
        if any(initial.get(name, 0) < 16 for name in choices):
            return False
    continuous = "route" in outcome or "loaded_payload" in outcome or "served_cup" in outcome
    if continuous or "step_targets" in outcome:
        if "served_cup" in outcome and (
            tuple(items) != (item, outcome["served_cup"]) or outcome.get("controls") != [item]
        ):
            return False
        try:
            goals = step_metadata(outcome)
        except ValueError:
            return False
        targets, ticks = goals.get("step_targets", ()), goals.get("step_ticks", ())
        expected = items if continuous else trial.get("frames_without_coverage", {})
        if (
            not ticks
            or not trial["frames"]
            or len(targets) != len(ticks)
            or set(targets) != set(expected)
            or not set(items).issubset(targets)
        ):
            return False
        # A loaded appliance run starts with the dish in plain sight.
        # A route can start with the bottle behind a closed fridge door.
        # Require a recent view of each target on its own approach.
        visits = list(zip(targets, ticks, strict=True))
        if "loaded_payload" in outcome:
            visits.insert(0, (outcome["loaded_payload"], 0))
        if "served_cup" in outcome:
            visits.insert(0, (outcome["served_cup"], 0))
            visits.append((outcome["served_cup"], trial["frames"][-1]["tick"]))
        if not all(
            any(
                camera["visible_pixels"].get(name, 0) >= 8
                for frame in trial["frames"]
                if 0 <= tick - frame["tick"] <= 150
                for camera in frame["sensors"].values()
            )
            for name, tick in visits
        ):
            return False
        if continuous:
            return True
        # Separate stages also keep their existing visibility checks across
        # the full grasp, transfer or control approach.
    if "controls" in outcome:
        # Fingers can cover a whole button during the press. Require the
        # correct control in view at reset and during its actual approach.
        if tuple(outcome["controls"]) != tuple(items):
            return False
        for key, tick in zip(items, outcome["step_ticks"]):
            seen = [
                f["tick"]
                for f in trial["frames"]
                if max(v["visible_pixels"].get(key, 0) for v in f["sensors"].values()) >= 8
            ]
            if not seen or seen[0] != 0 or not any(0 <= tick - t <= 150 for t in seen):
                return False
        return True
    if len(outcome.get("workpieces", ())) > 1:
        # Track the object currently being manipulated. A later grasp can
        # briefly hide an earlier object, especially in the same bowl.
        names = outcome["workpieces"]
        ends = placement_ticks(outcome)
        # A sequence visits the same body again. There is still only one
        # segmented instance per physical object in the camera buffers.
        bodies = (
            tuple(dict.fromkeys(names))
            if "transfers" in outcome.get("events", {})
            else tuple(names)
        )
        if bodies != tuple(items) or len(ends) != len(names):
            return False
        for frame in trial["frames"]:
            t = frame["tick"]
            index = sum(t > end for end in ends)
            # Check hidden contents on the first frame after uncovering.
            boxed = outcome.get("destination") in CONCEALED
            active = (names[min(index, len(names) - 1)],)
            if t == 0 and not boxed:
                active = names
            if boxed and ends[0] <= t < ends[0] + 25:
                active = names
            for name in active:
                if max(v["visible_pixels"][name] for v in frame["sensors"].values()) < 8:
                    return False
        return True
    if trial["frames_without_coverage"].get(item) != 0:
        return False
    if "placement_errors_m" in trial["outcome"]:
        switch = trial["outcome"]["step_ticks"][1]
        for frame in trial["frames"]:
            if (
                frame["tick"] >= switch
                and max(view["visible_pixels"][items[1]] for view in frame["sensors"].values()) < 8
            ):
                return False
    if "rack_opening_m" in trial["outcome"]:
        # The opaque door conceals the rack until opening, and the plate
        # disappears inside the bay as the rack retracts.
        opened, _, _, _, placed, retracted, _ = trial["outcome"]["step_ticks"]
        plate_window = (0, placed)
        if trial["outcome"].get("source") == "dishwasher_rack":
            plate_window = (trial["outcome"]["step_ticks"][1], trial["frames"][-1]["tick"])
        for name, start, end in ((items[1], *plate_window), (items[2], opened, retracted)):
            for frame in trial["frames"]:
                if (
                    start <= frame["tick"] <= end
                    and max(view["visible_pixels"][name] for view in frame["sensors"].values()) < 8
                ):
                    return False
        return True
    if trial["outcome"].get("source") == "drawer":
        # The utensil is hidden until the drawer opens.
        opened = trial["outcome"]["step_ticks"][0]
        return all(
            max(view["visible_pixels"][items[1]] for view in frame["sensors"].values()) >= 8
            for frame in trial["frames"]
            if frame["tick"] >= opened
        )
    retrieval = trial["outcome"].get("source") in {
        "refrigerator_shelf",
        "freezer_shelf",
        "oven",
        "upper_cabinet",
        "microwave",
    }
    if "step_ticks" in trial["outcome"] and item.endswith(".door"):
        ticks = trial["outcome"]["step_ticks"]
        opened, placed = ticks[0], ticks[-2]
        if retrieval:
            # During repositioning the empty arm can pass in front of the
            # shelf. Track the door throughout and the payload from one second
            # before contact through placement and the final closed pose.
            opened = trial["outcome"]["events"]["grasp"] - 250
            placed = ticks[-1]
        for frame in trial["frames"]:
            if (
                opened <= frame["tick"] <= placed
                and max(view["visible_pixels"][items[1]] for view in frame["sensors"].values()) < 8
            ):
                return False
    # Retrieval starts with the payload behind an opaque door. Require it
    # during the shelf pickup instead of at reset.
    if retrieval:
        items = (item,)
    first = trial["frames"][0]
    return all(
        max(view["visible_pixels"][name] for view in first["sensors"].values()) >= 8
        for name in items
    )


def door_view_side(places, items):
    for p in places:
        if p.asset.name == COLD_STORAGE:
            for joint in p.asset.joints:
                if f"{p.name}.{joint.name}" in items:
                    return -joint.axis[2]
        if p.name + ".door" not in items:
            continue
        if p.asset.name in ("dishwasher", "oven"):
            return -1
        if p.asset.name in ("cabinet", "microwave"):
            return -p.asset.joints[0].axis[2]
    return 0


def high_door(items):
    return "microwave.door" in items or any(item.startswith(COLD_STORAGE + ".") for item in items)


def transfer_view(places, root, items, destination):
    """Aim at both ends of an arm transfer in the parked robot's frame."""
    if "dishwasher.door" in items and "dishwasher.rack" in items:
        unit = next(p for p in places if p.name == "dishwasher")
        side = 1 if root[:3, 0] @ (unit.center - root[:3, 3]) > 0 else -1
        return side, (side * 0.34, -0.44, 0.79)
    if "oven.door" in items and "mini_loaf_pan" in items:
        oven = next(p for p in places if p.name == "oven")
        side = 1 if root[:3, 0] @ (oven.center - root[:3, 3]) > 0 else -1
        return side, (side * 0.32, -0.51, 0.87)
    if destination == "microwave" or ("microwave.door" in items and "ramekin" in items):
        unit = next(p for p in places if p.name == "microwave")
        side = unit.asset.joints[0].axis[2]
        return side, (side * 0.04, -0.69, 1.04)
    if destination == "upper_cabinet" or (
        "porcelain_demitasse" in items and any(n.endswith(".door") for n in items)
    ):
        return -1, (-0.05, -0.57, 1.28)
    if destination == "counter" and any(".drawer_" in name for name in items):
        item = next(p for p in places if p.name in items)
        side = 1 if root[:3, 0] @ (item.center - root[:3, 3]) > 0 else -1
        return side, (side * 0.38, -0.38, 0.86)
    if destination in ("counter", "refrigerator_shelf", "freezer_shelf") and any(
        name.endswith(".door") for name in items
    ):
        # Mirror both fixed views when the bottle starts across the aisle
        # from the usual right-hand worktop.
        bottle = next(p for p in places if p.name in items)
        side = -1 if root[:3, 0] @ (bottle.center - root[:3, 3]) > 0 else 1
        if destination == "counter":
            side = -side
        return None, (side * 0.11, -0.48, 1.0)
    # A plate or bowl placed on this same worktop needs a side view.
    # A centered transfer target would put both cameras behind the arm.
    if destination != "counter" and any(
        name in items for name in ("apple", "blue_plate", "small_bowl", "tomato_1")
    ):
        return None, (0, -0.53, 1.035)
    if destination in ("bowl", "sink"):
        return None, (0, -0.51, 1.015 if destination == "bowl" else 0.94)
    if destination not in ("drawer", "dishwasher_rack", "refrigerator_shelf"):
        return None, None
    item = next(p for p in places if p.name in items)
    side = 1 if root[:3, 0] @ (item.center - root[:3, 3]) > 0 else -1
    if destination == "refrigerator_shelf":
        return side, (0.0, -0.51, 1.08)
    if destination == "dishwasher_rack":
        return side, (side * 0.27, -0.52, 0.86)
    return side, (side * 0.44, -0.39, 0.81)


def _working_view(base, frames, items):
    """Find a fixed close-up that includes the entire recorded reach."""
    import numpy as np

    # Recover the recorded wrist camera's focus point at each tick. Use
    # the span of the path so a long dwell cannot shift the framing.
    mount = next((s for s in base.asset.sensors if s.name == "wrist"), None)
    if mount is None:
        return None, None
    distance = np.linalg.norm(np.subtract(mount.target_m, mount.eye_m))
    poses = np.asarray([f["sensors"]["wrist"]["calibration"]["camera_to_world_cv"] for f in frames])
    focus = poses[:, :3, 3] + distance * poses[:, :3, 2]
    reach = (focus - base.center) @ base.root[:3, :3]
    low, high = reach.min(axis=0), reach.max(axis=0)
    if np.linalg.norm(high - low) > 0.75:
        # Leave a long transfer in the wider inspection view.
        return None, None
    center = (low + high) / 2
    side = 1 if center[0] > 0 else -1
    offsets = ((0.74, 0.67, 0.45), (0.62, 0.58, 0.68), (0.42, 0.72, 0.65))
    if high_door(items):
        # Look through the opening from the side opposite the door swing.
        side = -side
        offsets = ((0.57, 0.74, 0.90), (0.67, 0.69, 0.63), (0.50, 0.82, 0.54))
    elif any(item.startswith("sink.") for item in items):
        # Include the basin, cup and stream below the faucet handle.
        side = -1
        center += (0, 0.12, -0.09)
        offsets = ((0.67, 0.28, 0.54), (0.52, 0.39, 0.72), (0.42, 0.24, 0.82))
    elif any(item.endswith((".rack", ".shelf")) for item in items):
        offsets = ((0.60, 0.78, 0.58), (0.44, 0.69, 0.74))
    elif "bottle" in items and low[2] > 1.0:
        # Look through the open door, parallel to the shelf.
        offsets = ((0.26, 0.77, 0.29), (0.17, 0.63, 0.41))
    eyes = [tuple(center + (sign * x, y, z)) for x, y, z in offsets for sign in (side, -side)]
    return tuple(center), eyes


def room_view(places, size, *, items=(), destination=None, frames=()):
    """Frame the robot and the worktop together, independent of the room size."""
    import numpy as np
    from robophysics.camera import Pinhole

    drawer = any(".drawer_" in item or item.endswith((".rack", ".shelf")) for item in items)
    uncovering = "pot_lid" in items and "pot" in items
    side_of_pull = door_view_side(places, items)
    base = next(p for p in places if p.name == "mobile_panda")
    # Check sightlines to the chassis, gripper and both ends of the working
    # area. A wall or tall appliance can block one side of the aisle.
    focus = np.array([[0, 0, 0.4], [0, 0, 1.35], [-0.2, -0.53, 1], [0.2, -0.53, 1]])
    if drawer:
        focus[2:] = [[-0.2, -0.60, 0.50], [-0.2, -0.40, 0.76]]
    if high_door(items):
        focus[2:] = [[0.22 * side_of_pull, -0.62, 1.08], [0.33 * side_of_pull, -0.38, 1.08]]
    elif side_of_pull:
        focus[2:] = [[0.2 * side_of_pull, -0.61, 0.71], [0.36 * side_of_pull, -0.26, 0.71]]
    direction, center = transfer_view(places, base.root, items, destination)
    from .activities import ACTIVITIES

    # Work either side of a real table, sink or cooktop. Destination names
    # can be shared by other tasks, so also check the first workpiece.
    site = next(
        (
            job.site
            for job in ACTIVITIES.values()
            if job.goal == destination and set(job.objects).intersection(items)
        ),
        None,
    )
    if site:
        center = (0, -0.52, 0.852 if site == "table" else 0.998)
    closeup = None
    if frames and items and not center and not uncovering:
        center, closeup = _working_view(base, frames, items)
    if center:
        focus = np.array([center]) + [[x, 0, z] for x in (-0.17, 0.17) for z in (-0.12, 0.12)]
    elif uncovering:
        focus = np.array([[x, -0.53, z] for x in (-0.20, 0.20) for z in (0.98, 1.24)])
    focus = focus @ base.root[:3, :3].T + base.center
    obstacles = []
    for place in places:
        if place.name == base.name or (uncovering and place.name in items):
            continue
        if place.name in {"kitchen_shell", "kitchen_enclosure", "ceiling"}:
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
        for x, y, z in ((1.78, 0.95, 2.34), (1.32, 1.14, 2.58), (1.15, 1.20, 2.50))
        for sign in (side, -side)
    ]
    if drawer:
        # The arm works to the left of the chassis. Prefer a clear view
        # from that side, including the lower pull and the gripper.
        eyes = [
            (-1.48, 0.52, 1.78),
            (-1.12, 0.89, 1.84),
            (-0.88, 1.1, 1.92),
            (-0.64, 0.72, 2.18),
            (-0.45, 1.05, 2.08),
        ] + eyes
    if side_of_pull:
        eyes = [
            (x * side_of_pull, y, z)
            for x, y, z in ((1.25, 0.86, 1.90), (0.95, 1.04, 2.05), (0.6, 1.0, 2.25))
        ] + eyes
    if closeup:
        eyes = closeup
    elif "oven.door" in items and "mini_loaf_pan" in items:
        eyes = [
            (direction * x, y, z)
            for x, y, z in ((1.14, 0.66, 1.49), (0.97, 0.72, 1.58), (1.02, 0.5, 1.40))
        ]
    elif "dishwasher.door" in items and "dishwasher.rack" in items:
        eyes = [
            (direction * x, y, z)
            for x, y, z in ((1.17, 0.60, 1.74), (1.04, 0.58, 1.85), (0.95, 0.55, 1.63))
        ]
    elif destination == "microwave" or ("microwave.door" in items and "ramekin" in items):
        eyes = [
            (direction * x, y, z)
            for x, y, z in ((0.97, 0.37, 1.69), (1.05, 0.45, 1.63), (0.8, 0.52, 1.85))
        ]
    elif destination == "upper_cabinet" or (
        "porcelain_demitasse" in items and any(n.endswith(".door") for n in items)
    ):
        eyes = [(-0.88, 0.64, 1.91), (-0.65, 0.84, 1.75), (-0.75, 0.52, 1.84)]
    elif destination == "sink":
        # See over the near rim after the fingers withdraw.
        eyes = [(sign * 0.51, -0.26, 1.96) for sign in (side, -side)]
    elif (
        center
        and destination in ("counter", "refrigerator_shelf", "freezer_shelf")
        and not direction
    ):
        direction_sign = np.sign(center[0])
        eyes = [(direction_sign * 0.15, 1.12, 1.94), (-direction_sign * 0.21, 0.92, 1.92)]
        if "refrigerator_bottom_freezer.door" in items:
            eyes.insert(0, (-0.52, 0.98, 2.15))
    elif destination == "refrigerator_shelf":
        # Stay inside the open door's sightline to the back of the shelf.
        eyes = [(direction * 0.18, 0.38, 1.89), (direction * 0.20, 0.10, 1.96)]
    elif center:
        eyes = [
            (sign * x, y, z)
            for x, y, z in ((0.94, 0.33, 1.64), (0.68, 0.48, 1.85))
            for sign in ((direction,) if direction else (side, -side))
        ]
    elif uncovering:
        # Leave the lid and vessel separated in projection at the end of the lift.
        eyes = [
            (sign * x, y, z)
            for x, y, z in ((0.91, 0.48, 1.68), (1.05, 0.30, 1.87))
            for sign in (side, -side)
        ]
    if site:
        # Keep the camera inside even a small breakfast nook, and high
        # enough to see past the arm and over a washing basin or skillet.
        item = next((p for p in places if p.name in items), None)
        if item is not None:
            side = 1 if base.root[:3, 0] @ (item.center - base.root[:3, 3]) > 0 else -1
        eyes = [
            (sign * x, y, center[2] + height)
            for x, y, height in ((0.54, -0.045, 0.805), (0.40, -0.20, 0.93), (0.22, -0.28, 1.02))
            for sign in (side, -side)
        ]
    eye = min(eyes, key=blocked)
    target = (-np.copysign(0.12, eye[0]), -0.24, 0.77)
    if drawer:
        target = (-0.10, -0.30, 0.68)
    if side_of_pull:
        target = (side_of_pull * 0.16, -0.32, 0.93 if high_door(items) else 0.70)
    if uncovering:
        target = (0, -0.39, 1.055)
    fovy = 39 if center else 36 if uncovering else 50
    if closeup and side_of_pull:
        fovy = 45
    if "dishwasher.door" in items and "dishwasher.rack" in items:
        fovy = 44
    if center and destination in ("counter", "refrigerator_shelf", "freezer_shelf"):
        fovy = 38 if direction else 46
    camera = Pinhole(*size, eye, center or target, up=(0, 0, 1), fovy=fovy)
    lens = camera.calibration(base.root)
    lens["far_clip_m"] = 100.0
    return lens


def route_views(size, root, *, microwave_side=0, dishwasher=None, tick=0):
    """Inspection views relative to the rolling chassis, clear of the lifting column."""
    from robophysics.camera import Pinhole

    def lens(eye, target, fovy):
        view = Pinhole(*size, eye, target, up=(0, 0, 1), fovy=fovy).calibration(root)
        view["far_clip_m"] = 100.0
        return view

    if dishwasher:
        # At the sink the stand and faucet are best seen from the counter
        # side. Move to the rack side during the last drive, before the arm
        # reaches across the door. Ease in and out at the parking poses.
        side, drive = dishwasher
        u = min(1.0, max(0.0, (tick - drive["start"]) / (drive["end"] - drive["start"])))
        u = u * u * (3 - 2 * u)

        def slide(a, b):
            return a + (b - a) * u

        front = lens(
            (side * slide(-0.31, 0.57), slide(0.09, 0.14), slide(1.75, 1.50)),
            (side * slide(-0.03, 0.35), slide(-0.55, -0.48), slide(0.89, 0.83)),
            slide(55, 54),
        )
    elif microwave_side:
        # Look over the shoulder on the keypad side so the wrist clears the keys.
        front = lens((0.25 * microwave_side, 0.07, 1.62), (0, -0.60, 1.03), 52)
    else:
        front = lens((0.44, 0.26, 1.70), (0, -0.58, 1.06), 58)
    return {"room": lens((-1.07, 0.78, 2.12), (0, -0.30, 0.81), 56), "front": front}


def room_frame(renderer, world, pose, lens):
    """Use the raw camera image, including walls and ceiling."""
    from PIL import Image

    rgb = renderer.render(world, pose, lens)
    return Image.fromarray(rgb)


def save_thumbnail(root, trial):
    """Use the same close-up as animated cards when motion is disabled."""
    from PIL import Image
    from robographics.profiles import DemoRenderer

    from ..sensor_demo import load_trajectory

    world, places, _, motion = load_trajectory(root, trial, 0)
    size = (1536, 864)
    if trial["outcome"].get("route"):
        base = next(p for p in places if p.name == trial["instance"])
        lens = route_views(size, base.root)["room"]
    else:
        lens = room_view(
            places,
            size,
            items=trial["frames_without_coverage"],
            destination=trial["outcome"].get("destination"),
            frames=trial["frames"],
        )
    image = room_frame(DemoRenderer(size, samples=1), world, motion["initial"], lens)
    image.resize((768, 432), Image.Resampling.LANCZOS).save(root / "kitchen.jpg", quality=89)
