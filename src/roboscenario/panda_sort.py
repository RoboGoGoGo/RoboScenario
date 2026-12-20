"""Object choice, lift, replacement and ordered sorting on the same two-package bench."""

import numpy as np

from . import panda_physics as panda

# Each pair of opposite orders has the same final arrangement. Keep one full
# instruction out of training while allowing each constituent transfer.
ORDERED = {
    f"{a}-then-{b}": (a, b)
    for a in panda.CHOICES
    if a != "still"
    for b in panda.CHOICES
    if b != "still"
    if all(x != y for x, y in zip(a.split("-"), b.split("-"), strict=True))
}
RESERVED = "green-orange-then-red-blue"
GOALS = {
    **panda.CHOICES,
    **{f"{c}-lift": f"Lift the {c} package and hold it up." for c in ("red", "green")},
    **{
        f"{c}-return": f"Lift the {c} package and put it back where it started."
        for c in ("red", "green")
    },
    **{
        key: panda.CHOICES[a][:-1] + ", then " + panda.CHOICES[b].lower()
        for key, (a, b) in ORDERED.items()
    },
}


def horizon(goal):
    return 2 * panda.STEPS + 16 if goal in ORDERED else panda.STEPS


def points(layout, floor, goal):
    color, target = goal.split("-")
    item = layout if color == "red" else layout["green"]
    z = floor + item["half_extents"][2]
    pick = np.r_[item["xy"], z]
    place = pick if target in ("lift", "return") else np.r_[layout["targets"][target], z]
    return pick, place


def path(layout, floor, start, goal, seed, grip):
    """Join two pick and place paths with a raised, open-gripper transit."""
    from .panda_scene import _sample, segment

    if goal == "still":
        return np.tile(np.r_[start, 0.0], (panda.STEPS, 1))
    first, *later = ORDERED.get(goal, (goal,))
    commands = _sample(start, *points(layout, floor, first), seed, grip)
    if goal.endswith("-lift"):
        # Finish the lift and hold at its apex instead of lowering and releasing.
        commands[38:] = commands[37]
    if not later:
        return commands
    pick, place = points(layout, floor, later[0])
    above = pick + [0, 0, 0.09]
    transit = segment(commands[-1, :3], above, steps=16, grip=-7)
    second = _sample(above, pick, place, seed + 1, grip)
    return np.concatenate((commands, transit, second))


def _single(trace, layout, goal, floor):
    if goal in panda.CHOICES:
        return panda.measure(trace, layout, goal, floor)
    color, mode = goal.split("-")
    i = int(color == "green")
    # The return destination is the initial package position, never a teacher waypoint.
    home = trace["body_position"][0, i, :2]
    result = panda.measure(trace, dict(layout, targets={"blue": home}), color + "-blue", floor)
    if mode == "return":
        return result
    del result["target_error_m"]
    del result["settled"]
    lift = trace["body_position"][:, i, 2] - trace["body_position"][0, i, 2]
    forces = trace["body_forces"][-6:, i]
    result["held"] = bool(
        lift[-6:].min() > 0.045 and forces[:, :2].min() > 0.1 and forces[:, 2].max() < 0.05
    )
    result["success"] = bool(
        result["held"]
        and result["undisturbed"]
        and result["pad_table_N"] < 0.05
        and lift.min() > -0.002
    )
    return result


def score(trace, layout, goal, floor):
    """Infer order and the handoff from contacts and measured withdrawal, never step counts."""
    if goal not in ORDERED:
        return _single(trace, layout, goal, floor)
    first, second = ORDERED[goal]
    i = int(first.startswith("green-"))
    contact = trace["body_forces"][:, :, :2].max(axis=2) >= 0.05
    a = np.flatnonzero(contact[:, i])
    b = np.flatnonzero(contact[:, 1 - i])
    if not len(a) or not len(b) or a[-1] >= b[0]:
        return dict(success=False, reason="missing or out-of-order contact")
    # Split after the first release, when the tool is highest between contacts.
    cut = int(a[-1] + np.argmax(trace["tcp"][a[-1] : b[0], 2]))
    if cut < 6 or len(contact) - cut < 7:
        return dict(success=False, reason="incomplete movement")

    def part(sl):
        return {k: v[sl] for k, v in trace.items()}

    left = panda.measure(part(slice(None, cut + 1)), layout, first, floor)
    right = panda.measure(part(slice(cut, None)), layout, second, floor)
    target = layout["targets"][first.split("-")[1]]
    error = float(np.linalg.norm(trace["body_position"][-6:, i, :2] - target, axis=1).max())
    return dict(
        success=left["success"] and right["success"] and error < 0.012,
        handoff_tick=cut,
        first=left,
        second=right,
        first_final_error_m=error,
    )


def contrasts(path):
    """Rescore each successful sort against every other instruction, including inverse orders."""
    from . import vla

    doc, digest = vla._manifest(path)
    schedule = doc["schedule"]
    if doc["format"] != vla.PATH_FORMAT or schedule["task"] != "sort":
        raise ValueError("Expected a Panda sort dataset")
    floor = panda._robot(
        panda.PAD_MODEL, schedule["sampling"]["physics_hz"] // panda.CONTROL_HZ
    ).floor
    counts = {goal: 0 for goal in GOALS}
    ambiguous = {}
    for key, row in doc["episodes"].items():
        if row["status"] != "success":
            continue
        data = vla._trajectory(path, key, row, doc["size"], len(doc["cameras"]))
        trace = vla._archive(path, "evaluation", key, row["evaluation_sha256"])
        trace.update(q=data["q"], tcp=data["tcp"])
        layout = panda.layout(row["layout_seed"], revision=schedule["revision"])
        goal = row["goal"]
        if score(trace, layout, goal, floor) != row["measurements"]:
            raise ValueError(f"{key} measurements changed")
        counts[goal] += 1
        extra = [g for g in GOALS if g != goal and score(trace, layout, g, floor)["success"]]
        if extra:
            ambiguous[key] = extra
    return dict(
        manifest_sha256=digest,
        successes=counts,
        alternative_checks=sum(counts.values()) * (len(GOALS) - 1),
        reversed_orders=sum(counts[g] for g in ORDERED),
        ambiguous=ambiguous,
    )
