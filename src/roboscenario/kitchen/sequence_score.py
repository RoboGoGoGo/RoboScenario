"""Score repeated actions against a single continuous, measured physics trace."""

import numpy as np
from roboassets.solids import body_frame

from .outcomes import _clear, _first


def _trace(station, data, i):
    name = station.items[i]
    obj = next(p for p in station.places if p.name == name)
    inv = np.linalg.inv(body_frame(obj.asset)[0])
    rotation = data["rotation"][:, i]
    root = data["position"][:, i] + rotation @ inv[:3, 3]
    grip = data["jaw_n"][:, i]
    held = (grip > 0.2).all(axis=1)
    free = (grip < 0.05).all(axis=1)
    force = data["support_n"][:, i]
    upright = (rotation @ inv[:3, 2])[:, 2] > 0.98
    settled = (
        free & upright & (force > 0.1) & (np.linalg.norm(data["velocity"][:, i], axis=1) < 0.01)
    )
    return root, held, free, force, settled


def parked(root, free, settled, point, begin, end):
    """Detect an interrupted release, sliding load or premature move."""
    return (
        end - begin >= 75
        and free[begin:end].all()
        and settled[begin:end].all()
        and np.linalg.norm(root[begin:end] - point, axis=1).max() < 0.005
    )


def score_sequence(station, data):
    visits = station.visits
    ticks = []
    errors = []
    actions = []
    events = {"transfers": actions}

    def result(failure=None):
        return dict(
            passed=failure is None,
            failure=failure,
            events=events,
            step_ticks=ticks,
            destination=station.destination,
            workpieces=[station.items[j] for j, _ in visits],
            errors_m=errors,
            result_label="Sequence complete",
            object_variant=station.seed % 3,
        )

    if not np.allclose(
        data["q"][:, station.locked], station.start[station.locked], atol=1e-7, rtol=0
    ):
        return result("base_or_torso_moved")
    if data["contact_n"].max() > 0.1:
        return result("jaw_hit_fixture")
    traces = [_trace(station, data, i) for i in range(len(station.items))]
    previous = {}
    for k, (i, goal) in enumerate(visits):
        root, held, free, force, settled = traces[i]
        name = station.items[i]
        after = ticks[-1] + 1 if ticks else 0
        grasp = _first(held, after=after)
        if grasp is None or not (force[max(0, grasp - 35) : grasp] > 0.1).any():
            return result("missed_grasp_" + name)
        start = previous.get(i, 0)
        touch = np.flatnonzero(~free[start : grasp + 1])
        if not len(touch) or start + int(touch[0]) < after:
            return result("out_of_order_" + name)
        if start and not parked(root, free, settled, root[start], start, start + int(touch[0])):
            return result("disturbed_between_grasps_" + name)
        if grasp <= start or np.linalg.norm(root[start:grasp] - root[start], axis=1).max() > 0.005:
            return result("moved_before_grasp_" + name)
        lifted = held & (force <= 0.1) & (root[:, 2] > root[start, 2] + 0.08)
        lift = _first(lifted, after=grasp)
        if lift is None:
            return result("no_lift_" + name)
        error = root - goal
        dist = np.linalg.norm(error[:, :2], axis=1)
        aligned = _first(lifted & (dist < 0.025), after=lift)
        loss = np.flatnonzero(~held[grasp:])
        if not len(loss) or aligned is None or grasp + loss[0] <= aligned:
            return result("lost_" + name)
        loss = int(grasp + loss[0])
        if abs(error[loss, 2]) > 0.006 or dist[loss] > 0.012:
            return result("dropped_" + name)
        at_goal = (dist < 0.012) & (abs(error[:, 2]) < 0.002)
        place = _first(settled & at_goal, after=loss, window=125)
        if place is None or place > loss + 425:
            return result("placement_" + name)
        ticks.extend((lift, place))
        previous[i] = place
        errors.append(float(dist[place]))
        events.setdefault("grasp_" + name, grasp)
        readings = force[place - 99 : place + 1]
        load = float(readings.mean())
        action = dict(workpiece=name, grasp=grasp, release=loss, support_n=load)
        if station.destination in {"weighed_citrus", "weighed_rolls"} and k % 2 == 0:
            if np.ptp(readings) > 0.01 or not np.isfinite(load):
                return result("unstable_scale_" + name)
            action["mass_g"] = round(load * 1000 / 9.81, 1)
        actions.append(action)

    for i, start in previous.items():
        root, _, free, _, settled = traces[i]
        goal = next(g for j, g in reversed(visits) if i == j)
        delta = root[start:] - goal
        if (
            not parked(root, free, settled, root[start], start, len(root))
            or np.linalg.norm(delta[:, :2], axis=1).max() >= 0.012
            or abs(delta[:, 2]).max() >= 0.002
        ):
            return result("displaced_" + station.items[i])
    if not _clear(station, data, moving=station.bodies):
        return result("scenery_overlap")
    return result()
