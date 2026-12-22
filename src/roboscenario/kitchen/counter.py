"""Open counter manipulation with interchangeable RoboAssets objects."""

import numpy as np

INGREDIENTS = {"tomato": "salad_tomato", "egg": "egg", "lime": "lime", "plum": "plum"}
FOOD_SETS = (("tomato", "egg"), ("lime", "plum"))
PANTRY = {"jar": "baby_food_jar", "tin": "tomato_paste"}
OBJECTS = {**INGREDIENTS, **PANTRY}
SETS = (*FOOD_SETS, tuple(PANTRY))
NAMES = {"jar": "baby food jar", "tin": "tomato paste tin"}
INSTRUCTIONS = {
    "slide": "Slide the {item} to the center of the work area without lifting it.",
    "carry": "Pick up the {item} and set it down at the center of the work area.",
    "show": "Hold the {item} up over the center of the work area, then return it to its original spot.",
    "swap": "Swap the {item} with the other item, moving the {item} first.",
}
TASKS = {
    f"{skill}_{key}": text.format(item=NAMES.get(key, key))
    for key in OBJECTS
    for skill, text in INSTRUCTIONS.items()
}
for key, other in (("jar", "tin"), ("tin", "jar")):
    TASKS["stack_" + key] = f"Stack the {NAMES[key]} on top of the {NAMES[other]}."
GOALS = {key: (OBJECTS[key.split("_")[1]], None) for key in TASKS}


def goals(keys):
    return tuple(
        f"{skill}_{key}"
        for key in keys
        for skill in INSTRUCTIONS
        if skill != "swap" or len(keys) == 2
    ) + (("stack_tin", "stack_jar") if set(keys) == set(PANTRY) else ())


def default_items(task):
    return next(pair for pair in SETS if task in goals(pair))


def sites(item):
    """Use catalog sites, or the straight wall of the cylindrical paste tin."""
    points = item.interaction_points()
    if item.name == PANTRY["jar"]:
        return {side + "_side": points["grasp_" + side] for side in ("left", "right")}
    if item.name == PANTRY["tin"]:
        radial = item.asset.radial
        return {
            side + "_side": (
                item.root @ [sign * radial.foot, 0.0, 0.4 * radial.sections[0][0], 1.0]
            )[:3]
            for side, sign in (("left", -1), ("right", 1))
        }
    return points


def trajectory(station, layout, move):
    base = station.arm.base.root
    obj = layout[station.item]

    def lateral(p):
        return float((p.root[:3, 3] - base[:3, 3]) @ base[:3, 0])

    def transfer(item, start, end, *, height=0.0, present=False):
        pickup, raised = station._poses(item, start)
        release, above = station._poses(item, end)
        release["torso"] += height + 0.003
        move(raised, 175, False)
        move(pickup, 200, False)
        move(pickup, 75, True)
        move(raised, 200, True)
        move(raised, 50, True)
        move("carry", 175, True)
        if present:
            _, center = station._poses(item, 0.0)
            move(center, 175, True)
            move(center, 200, True)
            move("carry", 175, True)
        move(above, 175, True)
        move(release, 200, True)
        move(release, 75, False)
        move(above, 200, False)
        move(above, 50, False)

    x = lateral(obj)
    if station.skill == "slide":
        # Lower open fingers around the body and use only the trailing pad.
        low, high = station._poses(obj, x)
        end = -np.sign(x) * (0.038 - obj.asset.radial.foot)
        push, _ = station._poses(obj, end)
        back, up = station._poses(obj, 0.0)
        move(high, 175, False)
        move(low, 225, False)
        move(push, 500, False)
        move(back, 100, False)
        move(up, 225, False)
        move(up, 75, False)
    elif station.skill in ("show", "carry"):
        show = station.skill == "show"
        transfer(obj, x, x if show else 0.0, present=show)
    else:
        other = layout[next(name for name in station.items if name != station.item)]
        y = lateral(other)
        if station.skill == "stack":
            transfer(obj, x, y, height=other.bounds[1, 2] - other.bounds[0, 2])
        else:
            transfer(obj, x, 0.0)
            move("carry", 150, False)
            transfer(other, y, x)
            move("carry", 150, False)
            transfer(obj, 0.0, y)


def evaluate(station, data):
    """Recover the requested sequence from contact and object traces."""
    from .outcomes import WINDOW, _clear, _first

    pos = data["position"]
    jaws = data["jaw_n"]
    supported = data["support_n"] > 0.1
    stacked = data["item_support_n"] > 0.1
    rise = pos[:, :, 2] - pos[0, :, 2]
    i = station.items.index(station.item)
    j = 1 - i
    skill = station.skill
    events = {}
    targets = list(station.items) if skill in ("swap", "stack") else [station.item]
    center = pos[0, i, :2].copy()
    axis = station.arm.base.root[:2, 0]
    center -= axis * ((center - station.arm.base.root[:2, 3]) @ axis)

    def outcome(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            targets=targets,
            peak_rise_m=float(rise[:, i].max()),
            final_delta_m=(pos[-1, i] - pos[0, i]).tolist(),
        )

    def untouched(k, start, stop):
        return (
            np.linalg.norm(pos[start:stop, k] - pos[start, k], axis=1).max() < 0.005
            and not (jaws[start:stop, k] > 0.1).any()
        )

    def distance(k, goal):
        return np.linalg.norm(pos[:, k, :2] - goal, axis=1)

    if (data["contact_n"] > 0.1).any():
        return outcome("jaw_hit_fixture")
    if len(station.items) == 2 and skill != "swap" and not untouched(j, 0, None):
        return outcome("disturbed_" + station.items[j])
    for k in range(len(station.items)):
        if np.ptp(pos[-WINDOW:, k], axis=0).max() > 0.001 or jaws[-WINDOW:, k].any():
            return outcome("not_released_and_still")
        r = data["rotation"][:, k]
        if ((r[-WINDOW:] @ r[0].T)[:, 2, 2] < 0.985).any():
            return outcome("not_upright")

    if skill == "slide":
        touch = jaws[:, i] > 0.1
        events["push"] = _first(touch.any(axis=1))
        if events["push"] is None or touch.all(axis=1).any() or touch.any(axis=0).sum() != 1:
            return outcome("expected_single_finger_push")
        if not supported[1:, i].all() or abs(rise[:, i]).max() > 0.002:
            return outcome("lifted_during_slide")
        if distance(i, center)[-WINDOW:].max() > 0.015:
            return outcome("missed_center")
        events["settled"] = _first(
            (distance(i, center) < 0.015) & ~touch.any(axis=1), events["push"]
        )
    else:
        legs = [(i, center)]
        if skill == "show":
            legs = [(i, pos[0, i, :2])]
        elif skill == "stack":
            legs = [(i, pos[0, j, :2])]
        elif skill == "swap":
            legs += [(j, pos[0, i, :2]), (i, pos[0, j, :2])]
        previous = 0
        for step, (k, goal) in enumerate(legs):
            prefix = station.items[k] + "_" if skill == "swap" else ""
            if step == 2:
                prefix = "return_" + prefix
            held = (jaws[:, k] > 0.2).all(axis=1) & ~supported[:, k] & ~stacked[:, k]
            lift = _first(held & (rise[:, k] >= 0.08), previous)
            events[prefix + "lift"] = lift
            if lift is None:
                return outcome("no_grasped_lift")
            after = lift
            if skill == "show":
                still = np.linalg.norm(data["velocity"][:, k], axis=1) < 0.02
                after = _first(
                    held & still & (rise[:, k] > 0.15) & (distance(k, center) < 0.03), lift, 125
                )
                events["presented"] = after
                if after is None:
                    return outcome("missing_presentation")
            dist = distance(k, goal)
            arrival = _first(held & (dist < 0.04) & (rise[:, k] > 0.06), after)
            if arrival is None or not held[lift : arrival + 1].all():
                return outcome("lost_during_transfer")
            on_target = supported[:, k] & (abs(rise[:, k]) < 0.002)
            if skill == "stack":
                lower = next(p for p in station.places if p.name == station.items[j])
                height = lower.bounds[1, 2] - lower.bounds[0, 2]
                on_target = (
                    stacked[:, k]
                    & ~supported[:, k]
                    & supported[:, j]
                    & (abs(rise[:, k] - rise[:, j] - height) < 0.002)
                )
            placed = on_target & (dist < 0.015) & (jaws[:, k] == 0).all(axis=1)
            settled = _first(placed, arrival)
            events[prefix + "settled"] = settled
            if settled is None or ((skill != "swap" or step > 0) and not placed[-WINDOW:].all()):
                return outcome("not_settled_at_destination")
            if skill == "swap" and not untouched(1 - k, previous, settled + 1):
                return outcome("wrong_order")
            previous = settled
    moving = station.items if skill == "swap" else (station.item,)
    if not all(_clear(station, data, name) for name in moving):
        return outcome("scenery_overlap")
    return outcome()
