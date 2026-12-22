"""Rearrange a two-item stack on the Home kitchen coffee counter."""

import numpy as np

from . import counter

# The parked robot faces local -Y, so its left is local +X.
SIDES = {"left": 0.18, "right": -0.18}
PAIRS = (("jar", "tin"), ("tin", "jar"))  # bottom, top
TASKS, GOALS, ITEMS = {}, {}, {}
for bottom, top in PAIRS:
    lower, upper = counter.NAMES[bottom], counter.NAMES[top]
    for side in SIDES:
        other = "right" if side == "left" else "left"
        for skill, text in {
            "unstack": f"Take the {upper} off the {lower} and put it on the {side}. Leave the {lower} in place.",
            "invert": f"Reverse the stack on the {side}. Put the {upper} down first, then stack the {lower} on it.",
            "spread": f"Put the {upper} on the {side}, then slide the {lower} to the {other} without lifting it.",
            "rebuild": f"Rebuild the stack on the {side} with the {upper} still on top. Set it on the {other} while moving the {lower}.",
        }.items():
            key = f"{skill}_{top}_{side}"
            TASKS[key] = text
            GOALS[key] = (counter.PANTRY[top], side)
            ITEMS[key] = (bottom, top)


def goals(keys):
    if not isinstance(keys, (list, tuple)) or tuple(keys) not in PAIRS:
        raise ValueError("Choose jar and tin in bottom-to-top order")
    return tuple(key for key, pair in ITEMS.items() if pair == tuple(keys))


def trajectory(s, layout, move):
    base = s.arm.base.root
    lower, upper = (layout[name] for name in s.items)
    start = (lower.root[:3, 3] - base[:3, 3]) @ base[:3, 0]
    side = SIDES[s.landmark]
    height = np.ptp(lower.bounds[:, 2])

    def transfer(obj, x, y, pickup_z=0, release_z=0):
        grasp, up = s._poses(obj, x)
        release, above = s._poses(obj, y)
        # The upper object's authored grasp is elevated by the initial stack.
        offset = height if obj is upper else 0
        grasp["torso"] += pickup_z - offset
        release["torso"] += release_z - offset + 0.003
        if s.moves:
            move("carry", 200, False)
        move(up, 225, False)
        move(grasp, 300, False)
        move(grasp, 75, True)
        move(up, 300, True)
        move("carry", 225, True)
        move(above, 225, True)
        move(release, 300, True)
        move(release, 75, False)
        move(above, 300, False)
        move(above, 50, False)

    transfer(upper, start, -side if s.skill == "rebuild" else side, pickup_z=height)
    if s.skill == "invert":
        transfer(lower, start, side, release_z=np.ptp(upper.bounds[:, 2]))
    elif s.skill == "rebuild":
        transfer(lower, start, side)
        transfer(upper, -side, side, release_z=height)
    elif s.skill == "spread":
        # Slide with the trailing finger. Recenter the open grip before withdrawal.
        low, high = s._poses(lower, start)
        push, _ = s._poses(lower, -side - np.sign(side) * (0.038 - lower.asset.radial.foot))
        back, up = s._poses(lower, -side)
        move("carry", 200, False)
        move(high, 225, False)
        move(low, 250, False)
        move(push, 550, False)
        move(back, 100, False)
        move(up, 225, False)
        move(up, 75, False)


def score(s, data):
    """Recover each pickup, support change and release from the recorded contacts."""
    from .outcomes import WINDOW, _clear, _first

    objects = {p.name: p for p in s.places}
    heights = np.array([np.ptp(objects[k].bounds[:, 2]) for k in s.items])
    pos = data["position"]
    jaws = data["jaw_n"]
    supported = data["support_n"] > 0.1
    stacked = data["item_support_n"] > 0.1
    free = (jaws == 0).all(axis=2)
    held = (jaws > 0.2).all(axis=2) & ~supported & ~stacked
    upright = (data["rotation"] @ data["rotation"][0].transpose(0, 2, 1))[:, :, 2, 2] > 0.985
    z = pos[:, :, 2] - pos[0, :, 2] + [0, heights[0]]
    on_counter = supported & ~stacked & (abs(z) < 0.002)
    axis = s.arm.base.root[:2, 0]
    start = pos[0, 0, :2]
    center = start - axis * ((start - s.arm.base.root[:2, 3]) @ axis)
    side = SIDES[s.landmark]
    events = {}

    def outcome(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            targets=list(s.items),
            peak_rise_m=float((z - z[0]).max()),
            final_delta_m=(pos[-1, 1] - pos[0, 1]).tolist(),
        )

    def on_top(k):
        offset = np.linalg.norm(pos[:, 0, :2] - pos[:, 1, :2], axis=1)
        return (
            stacked[:, k]
            & ~supported[:, k]
            & on_counter[:, 1 - k]
            & (abs(z[:, k] - z[:, 1 - k] - heights[1 - k]) < 0.002)
            & (offset < 0.012)
        )

    if not on_top(1)[1 : WINDOW + 1].all():
        return outcome("missing_initial_stack")
    if (data["contact_n"] > 0.1).any():
        return outcome("jaw_hit_fixture")
    if not (upright & free)[-WINDOW:].all() or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001:
        return outcome("not_released_and_still")

    def distance(k, x):
        return np.linalg.norm(pos[:, k, :2] - (center + axis * x), axis=1)

    # Each leg is inferred in order. A later regrasp is legal only after
    # the top object has rested on the worktop and the base has moved.
    legs = [(1, -side if s.skill == "rebuild" else side, False, "top")]
    if s.skill == "invert":
        legs.append((0, side, True, "invert"))
    elif s.skill == "rebuild":
        legs.extend([(0, side, False, "base"), (1, side, True, "rebuild")])
    elif s.skill == "spread":
        legs.append((0, -side, False, "slide"))

    previous = 0
    for k, x, stack, label in legs:
        dist = distance(k, x)
        if label == "slide":
            touch = jaws[:, k] > 0.1
            contact = _first(touch.any(axis=1), previous)
            if contact is None or touch.any(axis=0).sum() != 1:
                return outcome("expected_one_finger_slide")
            if not on_counter[1:, k].all() or not upright[:, k].all():
                return outcome("lifted_during_slide")
            events["slide"] = contact
            arrival = contact
        else:
            lift = _first(held[:, k] & (z[:, k] - z[previous, k] > 0.08), previous)
            if lift is None:
                return outcome("no_grasped_lift")
            events[label + "_lift"] = lift
            arrival = _first(held[:, k] & (dist < 0.035) & (z[:, k] > 0.08), lift)
            if arrival is None or not held[lift : arrival + 1, k].all():
                return outcome("lost_during_transfer")
        placed = (
            (on_top(k) if stack else on_counter[:, k]) & (dist < 0.015) & free[:, k] & upright[:, k]
        )
        settled = _first(placed, arrival)
        if settled is None:
            return outcome("missed_" + label)
        if label != "top" or s.skill != "rebuild":
            if not placed[settled:].all():
                return outcome("disturbed_placement")
        # Do not bump, hold or drag the bystander while manipulating its partner.
        other = 1 - k
        stop = None if label == "top" and s.skill == "unstack" else settled + 1
        shift = pos[previous:stop, other] - pos[previous, other]
        if np.linalg.norm(shift, axis=1).max() > 0.005 or (jaws[previous:stop, other] > 0.1).any():
            return outcome("disturbed_" + s.items[other])
        events[label + "_settled"] = settled
        previous = settled
    if not all(_clear(s, data, name) for name in s.items):
        return outcome("scenery_overlap")
    return outcome()
