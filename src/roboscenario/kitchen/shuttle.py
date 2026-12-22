"""Two work surfaces, one gripper. Start with one object on each side of the aisle."""

import numpy as np
import roboassets as ra

from . import counter, drive

PAIRS = tuple(pair for keys in counter.SETS for pair in (keys, keys[::-1]))
TASKS, GOALS, ITEMS = {}, {}, {}
for a, b in PAIRS:
    at_counter = counter.NAMES.get(a, a)
    at_island = counter.NAMES.get(b, b)
    commands = {
        "gather": f"Leave the {at_counter} in place. Bring the {at_island} from the island to the center of the coffee counter.",
        "exchange": f"Take the {at_counter} to the island by the cup, then bring the {at_island} back to the spot the {at_counter} occupied.",
    }
    if a in counter.PANTRY:
        commands["stack_island"] = (
            f"Carry the {at_counter} to the island and stack it on the {at_island}."
        )
        commands["stack_counter"] = (
            f"Fetch the {at_island} from the island and stack it on the {at_counter} on the coffee counter."
        )
    for action, text in commands.items():
        task = f"{action}_{a}_{b}"
        TASKS[task] = text
        ITEMS[task] = (a, b)
        GOALS[task] = (counter.OBJECTS[a if action in ("exchange", "stack_island") else b], action)


def goals(keys):
    if not isinstance(keys, (list, tuple)) or tuple(keys) not in PAIRS:
        raise ValueError("Choose one shuttle pair in counter, island order")
    return tuple(task for task, pair in ITEMS.items() if pair == tuple(keys))


def destinations(action, start):
    """Return the ordered placements in world coordinates."""
    if action == "stack_island":
        return [drive.target("bowl")]
    if action == "exchange":
        return [drive.target("cup"), list(start)]
    if action == "stack_counter":
        return [list(start)]
    return [[1.11, start[1], start[2]]]


def trajectory(s, layout, move):
    first, second = (layout[k] for k in s.items)
    base = s.arm.base
    x = (first.root[:3, 3] - base.root[:3, 3]) @ base.root[:3, 0]
    y = drive.LANDINGS["bowl"]
    wheels = np.zeros(2)

    def segment(pose, n, closed, travel=0.0, yaw=0.0):
        wheels[:] += ra.robots.wheel_angles(base.asset, travel, yaw)
        move(pose, n, closed)
        s.moves[-1][0][:2] = wheels

    def cross(sign, loaded):
        segment("carry", 525, loaded, travel=-0.45)
        segment("carry", 800, loaded, yaw=sign * np.pi)
        segment("carry", 525, loaded, travel=0.45)
        segment("carry", 75, loaded)

    def pickup(obj, lateral):
        grasp, above = s._poses(obj, lateral)
        segment(above, 225, False)
        segment(grasp, 225, False)
        segment(grasp, 75, True)
        segment(above, 200, True)
        segment("carry", 225, True)

    def place(obj, lateral, support=None):
        release, above = s._poses(obj, lateral)
        release["torso"] += 0.003
        if support:
            release["torso"] += np.ptp(support.bounds[:, 2])
        segment(above, 225, True)
        segment(release, 225, True)
        segment(release, 75, False)
        segment(above, 225, False)
        segment(above, 75, False)

    loaded = s.landmark in ("exchange", "stack_island")
    if loaded:
        pickup(first, x)
    cross(1, loaded)
    if s.landmark == "stack_island":
        place(first, y, second)
        return
    if loaded:
        place(first, drive.LANDINGS["cup"])
        segment("carry", 225, False)
    pickup(second, y)
    cross(-1, True)
    place(
        second, 0 if s.landmark == "gather" else x, first if s.landmark == "stack_counter" else None
    )


def score(s, data):
    """Derive each trip from wheel motion, contact, and measured rest positions."""
    from .outcomes import WINDOW, _clear, _first

    axle, yaw, wheels, travel, residual, invalid = drive.odometry(s, data)
    action = s.landmark
    exchange = action == "exchange"
    stacking = action.startswith("stack_")
    legs = (0, 1) if exchange else (s.items.index(s.item),)
    objects = {p.name: p for p in s.places}
    goals_m = destinations(action, objects[s.items[0]].center)
    events = {}
    placements = []
    pos = data["position"]
    rise = pos[:, :, 2] - pos[0, :, 2]
    jaws = data["jaw_n"]
    support = data["support_n"] > 0.1
    island = data["island_support_n"] > 0.1
    surfaces = (support & ~island, island)
    stacked = data["item_support_n"] > 0.1
    stopped = (abs(data["v"][:, :2]) < 0.04).all(axis=1)
    docks = (
        (np.linalg.norm(axle[:, :2] - axle[0, :2], axis=1) < 0.025) & (abs(yaw) < 0.035) & stopped,
        (np.linalg.norm(axle[:, :2] - [1.11, 0.12], axis=1) < 0.025)
        & (abs(abs(yaw) - np.pi) < 0.035)
        & stopped,
    )

    def outcome(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            placements=placements,
            travel_m=float(abs(np.diff(travel)).sum()),
            turn_deg=float(np.rad2deg(yaw[-1])),
            wheel_rad=wheels[-1].tolist(),
            odometry_error_m=float(residual.max()),
            destination=drive.ISLAND if legs[-1] == 0 else s.support,
            peak_rise_m=float(rise[:, legs[0]].max()),
            final_delta_m=(pos[-1, legs[0]] - pos[0, legs[0]]).tolist(),
        )

    if invalid:
        return outcome("inconsistent_wheel_motion")
    if (data["contact_n"] > 0.1).any():
        return outcome("jaw_hit_fixture")

    def untouched(k, stop):
        return (
            np.linalg.norm(pos[:stop, k] - pos[0, k], axis=1).max() < 0.005
            and not (jaws[:stop, k] > 0.1).any()
        )

    for k in (0, 1):
        if k not in legs and not untouched(k, None):
            return outcome("disturbed_" + s.items[k])
        rotations = data["rotation"][:, k]
        if ((rotations[-WINDOW:] @ rotations[0].T)[:, 2, 2] < 0.985).any():
            return outcome("not_upright")
    previous = 0
    if legs[0] == 1:
        previous = _first(docks[1])
        if previous is None:
            return outcome("missed_island")
        events["at_island"] = previous
    for k, goal in zip(legs, goals_m, strict=True):
        prefix = "out_" if k == 0 else "back_"
        if previous and not untouched(k, previous + 1):
            return outcome("wrong_pickup_order")
        held = (jaws[:, k] > 0.2).all(axis=1) & ~support[:, k] & ~stacked[:, k]
        raised = held & (rise[:, k] > 0.08)
        lift = _first(raised & docks[k], previous)
        if lift is None or not surfaces[k][previous:lift, k].any():
            return outcome("no_grasped_lift")
        events[prefix + "lift"] = lift
        backed = _first(travel - travel[lift] < -0.38, lift)
        if backed is None:
            return outcome("no_departure")
        events[prefix + "departure"] = backed
        arrived = _first(docks[1 - k], backed)
        if arrived is None or not raised[lift : arrived + 1].all():
            return outcome("lost_during_drive")
        events[prefix + "arrival"] = arrived
        distance = np.linalg.norm(pos[:, k, :2] - goal[:2], axis=1)
        above = _first(held & (distance < 0.04) & (rise[:, k] > 0.06), arrived)
        if above is None or not held[lift : above + 1].all():
            return outcome("lost_during_transfer")
        on_target = surfaces[1 - k][:, k] & ~stacked[:, k] & (abs(rise[:, k]) < 0.002)
        if stacking:
            height = np.ptp(objects[s.items[1 - k]].bounds[:, 2])
            on_target = (
                stacked[:, k]
                & ~support[:, k]
                & surfaces[1 - k][:, 1 - k]
                & (abs(rise[:, k] - rise[:, 1 - k] - height) < 0.002)
            )
        placed = on_target & (distance < 0.015) & (jaws[:, k] == 0).all(axis=1)
        settled = _first(placed & docks[1 - k], above)
        if (
            settled is None
            or not placed[settled:].all()
            or np.ptp(pos[-WINDOW:, k], axis=0).max() > 0.001
        ):
            return outcome("not_settled_at_destination")
        events[prefix + "settled"] = settled
        placements.append(
            dict(
                item=s.items[k],
                destination=drive.ISLAND if k == 0 else s.support,
                support=s.items[1 - k] if stacking else None,
                target_m=goal,
            )
        )
        previous = settled
    if not docks[1 - legs[-1]][-WINDOW:].all():
        return outcome("missed_final_dock")
    if not all(_clear(s, data, s.items[k]) for k in legs):
        return outcome("scenery_overlap")
    return outcome()
