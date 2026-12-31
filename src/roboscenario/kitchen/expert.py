"""Plan free-object pickups using simulator geometry and measured pad contact."""

from copy import copy
from itertools import islice
from random import Random

import numpy as np
from roboassets.solids import body_frame

from . import extended, outcomes
from .layout import NoWorktopError


def _samples(plan):
    """Sample the same joint interpolants used for tracking, including every endpoint."""
    start = plan.start
    index = 0
    yield start, False
    for end, _, grasp in plan.moves:
        if hasattr(plan, "path"):
            if end == index:
                yield plan.path[end], grasp
            for q in plan.path[index + 1 : end + 1]:
                yield q, grasp
            index = end
        else:
            for q in np.linspace(start, end, 25)[1:]:
                yield q, grasp
            start = end


def _fits_grasp(plan, item, root):
    """Check open jaw span and pad height against the placed contact envelope."""
    q = next(q for q, closed in _samples(plan) if closed).copy()
    q[plan.jaws] = 0
    tips = plan.arm.points(dict(zip(plan.model.joint_names, q, strict=True)))
    pads = np.array([tips[side + "_contact"] for side in ("left", "right")])
    local = (pads - root[:3, 3]) @ root[:3, :3]
    center = local.mean(axis=0)
    for part in item.asset.parts:
        if not part.collision:
            continue
        offset = center - part.center
        if abs(offset[2]) > part.half[2] - 0.003 or abs(offset[1]) >= part.half[1]:
            continue
        # Nominal top-down grasps straddle the object along its local X axis.
        if abs(local[1, 0] - local[0, 0]) / 2 > abs(offset[0]) + part.half[0]:
            return True
    return False


def clear_path(plan, root):
    """Estimate the carried volume at the midpoint of the opposing finger pads."""
    poses, roots = [], []
    relative = None
    for q, grasp in _samples(plan):
        if (
            not np.isfinite(q).all()
            or np.any(q < plan.model.limits[:, 0])
            or np.any(q > plan.model.limits[:, 1])
        ):
            return False
        if grasp:
            pose = dict(zip(plan.model.joint_names, q, strict=True))
            points = plan.arm.points(pose)
            center = (points["left_contact"] + points["right_contact"]) * 0.5
            if relative is None:
                relative = root[:3, 3] - center
            root = root.copy()
            root[:3, 3] = center + relative
        roots.append(root)
        poses.append(q)
    return outcomes._clear(plan, {"q": poses}, planned_roots=roots)


def candidates(station):
    """Prefer a reproducible path, keeping the calibrated grasp as a fallback."""
    if station.item == extended.SPOON:
        # The thin bridge under the handle leaves no vertical margin to jitter.
        yield 0.0, 0.025, 0.0
        return
    rng = Random(f"pickup/{station.item}/{station.seed}")
    direction = rng.choice((-1, 1))
    # The low-profile peeler and tall bottle have narrow stable contact bands.
    delicate = station.destination in ("drawer", "refrigerator_shelf", "sink", "dishwasher_rack")
    # Start at the actual equator of a whole fruit to avoid tipping on release.
    whole = (getattr(station, "design", None) or {}).get("ingredients", {}).get(station.item)
    if not delicate and not (whole and station.destination):
        yield (
            direction * 0.002,
            rng.uniform(0.008, 0.023),
            direction * 0.025 if hasattr(station, "path") else 0.0,
        )
    yield 0.0, 0.0, 0.0
    if whole and station.destination:
        # Clearance changes the carry path, not the contact band. The pads
        # can squeeze a rounded fruit out if shifted above its equator.
        yield 0.0, 0.032, 0.0
    yield 0.002, 0.032, 0.0
    yield -0.002, 0.012, -direction * 0.035 if hasattr(station, "path") else 0.0


def select(station, root, *, avoid=None):
    item = next(p for p in station.places if p.name == station.item)
    for index, (dz, rise, bend) in enumerate(candidates(station)):
        if dz == avoid:
            continue
        plan = copy(station)
        if dz or rise or bend or not np.array_equal(root, item.root):
            try:
                plan.plan_grasp(root[:3, 3], dz, rise, bend)
            except (ValueError, np.linalg.LinAlgError):
                continue
        if _fits_grasp(plan, item, root) and clear_path(plan, root):
            return plan, dict(candidate=index, grasp_shift_m=dz, extra_lift_m=rise, bend_m=bend)
    raise NoWorktopError("No clear grasp and carry path for this pickup")


def pinch_ticks(station):
    # Both programs approach, descend and close before lifting.
    return sum(n for _, n, _ in station.moves[:3])


def lengths(station):
    """Duration of a normal attempt, a retry, or a safe retreat after a miss."""
    if not hasattr(station, "plan_grasp"):
        return {station.steps}
    cycle = 2 * pinch_ticks(station)
    return {station.steps, cycle, cycle + station.steps, 2 * cycle}


def _retreat(plan, grip_n):
    """Open in place, then reverse the two approach segments without resetting."""
    reverse = copy(plan)
    (high, approach, _), (low, descent, _), (_, close, _) = plan.moves[:3]
    if hasattr(plan, "path"):
        reverse.approach, home = low, 0
    else:
        reverse.start, home = low, plan.start
    reverse.moves = [(low, close, False), (high, descent, False), (home, approach, False)]
    yield from reverse.teacher(grip_n)


def _measured_root(station, item, state):
    frame = np.eye(4)
    for field, col in (("rotation", slice(3)), ("position", 3)):
        frame[:3, col] = state[station.world.key(item.name + ".body", field)]
    return frame @ np.linalg.inv(body_frame(item.asset)[0])


def teacher(station, grip_n, feedback, report):
    """Require bilateral contact before lift. Retry once in the same physical scene."""
    item = next(p for p in station.places if p.name == station.item)
    root = item.root
    report["attempts"] = []
    avoid = None
    for attempt in range(2):
        try:
            plan, detail = select(station, root, avoid=avoid)
        except NoWorktopError:
            if not attempt:
                raise
            report["stop"] = "no_clear_retry"
            return
        report["attempts"].append(detail)
        controls = plan.teacher(grip_n)
        yield from islice(controls, pinch_ticks(plan))
        tick, forces, _ = feedback()
        detail["pinch_tick"] = tick
        detail["contact"] = bool((forces > 0.2).all())
        if detail["contact"]:
            yield from controls
            return
        yield from _retreat(plan, grip_n)
        if attempt:
            report["stop"] = "missed_twice"
            return
        _, _, state = feedback()
        root = _measured_root(station, item, state)
        displacement = root[:3, 3] - item.root[:3, 3]
        if (
            abs(displacement[2]) > 0.003
            or np.linalg.norm(displacement[:2]) > 0.025
            or root[2, 2] < 0.99
        ):
            report["stop"] = "object_displaced"
            return
        avoid = detail["grasp_shift_m"]
