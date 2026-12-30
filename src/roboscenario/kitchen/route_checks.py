"""Verify a single 250 Hz trajectory across the furnished kitchen."""

from copy import copy
from dataclasses import replace

import numpy as np
from roboassets.solids import body_frame

from . import DT
from .appliance_jobs import ROUTES
from .loading import open_hinge
from .outcomes import _clear, _first
from .route import Crossing


def _position_errors(route, base, odom, distance=0):
    """Measure the displacement and heading from a worktop's parking frame."""
    frame = np.linalg.inv(route.arm.base.root) @ base.root
    start = (frame @ [*route.drive.axle, 1])[:2] - route.drive.axle[:2]
    goal = start - np.asarray(distance)[..., None] * frame[:2, 1]
    offset = np.linalg.norm(odom[:, :2] - goal, axis=1)
    heading = odom[:, 2] - base.yaw + route.arm.base.yaw
    return offset, abs(np.arctan2(np.sin(heading), np.cos(heading)))


def _scenery(route, data, tick, stop):
    """Keep the actual kitchen, including objects left by earlier operations."""
    places = {p.name: p for p in route.places}
    for index, name in enumerate(route.bodies):
        place = places[name]
        inverse = np.linalg.inv(body_frame(place.asset)[0])
        p = data["position"][tick, index]
        r = data["rotation"][tick, index]
        yaw = np.arctan2(*(r @ inverse[:3, 0])[:2][::-1])
        places[name] = replace(place, center=tuple(p + r @ inverse[:3, 3]), yaw=float(yaw))
    if "sink.spout" in route.fixtures:
        angle = data["fixture_q"][tick, route.fixtures.index("sink.spout")]
        if angle > 1:
            # Preserve the measured swivel even though the gripper has let go.
            sink = places["sink"]
            joints = tuple(
                replace(j, travel=float(angle)) if j.name == "spout" else j
                for j in sink.asset.joints
            )
            sink = replace(sink, asset=replace(sink.asset, joints=joints))
            places["sink"] = open_hinge(places, sink, "spout", "sink_spout")
            if getattr(stop, "destination", None) == "sink":
                stop.receiver = stop.pad = places["sink"]
    return tuple(places.values())


def _continuous(route, data):
    if len(data["q"]) != route.steps + 1 or len(data["effort"]) != route.steps:
        return "incomplete_route"
    try:
        route.drive.validate(data["q"], data["odometry"])
    except ValueError:
        return "wheel_slip"
    for position, velocity in (("q", "v"), ("position", "velocity")):
        if not np.allclose(
            np.diff(data[position], axis=0), DT * data[velocity][1:], atol=1e-7, rtol=0
        ):
            return "state_discontinuity"
    if not np.allclose(data["q"][0], route.start, atol=1e-7, rtol=0):
        return "wrong_start"
    if np.any(abs(data["effort"]) > route.model.effort):
        return "motor_overload"
    if np.any(data["contact_n"] > 0.1):
        return "incidental_contact"
    return None


def _matches_reset(route, data):
    """Require the actual initial placements, including articles used only at the end."""
    state = route.initial["state"]
    for i, name in enumerate(route.bodies):
        for field in ("position", "rotation", "velocity", "angular_momentum"):
            key = route.world.key(name + ".body", field)
            if not np.allclose(data[field][0, i], state[key], atol=1e-7, rtol=0):
                return False
    initial = [state[route.world.key(key, "q")] for key in route.fixtures]
    return np.allclose(data["fixture_q"][0], initial, atol=1e-7, rtol=0)


def _undisturbed(route, data, plan, frame, last_used):
    """Bound motion since release, even across several intervening stops."""
    driving = isinstance(plan, Crossing)
    active = () if driving else plan.bodies
    targets = () if driving else plan.items
    if "edge_n" in data and not hasattr(plan, "push_edge") and np.any(data["edge_n"][frame] > 0.1):
        return "unexpected_door_contact"
    for i, name in enumerate(route.items):
        if name not in targets and np.any(data["jaw_n"][frame, i] > 0.1):
            return "unexpected_contact_" + name
    for i, name in enumerate(route.fixtures):
        if name in targets:
            continue
        values = data["fixture_q"][:, i]
        if np.max(abs(values[frame] - values[last_used.get(name, 0)])) > 0.001:
            return "unexpected_motion_" + name
    for i, name in enumerate(route.bodies):
        if name in active:
            continue
        # Body axes are the solver's principal inertia axes. For objects
        # with handles (cups especially), none need point up the vessel.
        place = next(p for p in route.places if p.name == name)
        inverse = np.linalg.inv(body_frame(place.asset)[0])
        rotation = data["rotation"][frame, i]
        positions = data["position"][frame, i] + rotation @ inverse[:3, 3]
        anchor = last_used.get(name, 0)
        origin = data["position"][anchor, i] + data["rotation"][anchor, i] @ inverse[:3, 3]
        up = rotation @ inverse[:3, 2]
        supported = data["support_n"][frame, i]
        if (
            np.linalg.norm(positions - origin, axis=1).max() > 0.003
            or (supported[1:] < 0.1).any()
            or (up[:, 2] < 0.98).any()
        ):
            return "displaced_" + name
    return None


def _arrival(route, data, plan, destination):
    offset, yaw = _position_errors(route, destination, data["odometry"])
    near = (offset < 0.003) & (yaw < 0.003)
    parked = near & (abs(data["v"][:, :2]).max(axis=1) < 0.01)
    arrival = _first(parked)
    if arrival is None or offset[0] < 0.1 or not near[arrival:].all():
        return None
    if not _clear(plan, data, moving=()):
        return None
    return arrival


def _at_worktop(route, offset, angle):
    """Bound every corner of the moving bumper to 3 mm from its reference path."""
    bumper = next(p for p in route.arm.base.asset.parts if p.name == "bumper")
    half = abs(np.asarray(bumper.center)[:2] - route.drive.axle[:2]) + bumper.half[:2]
    radius = np.linalg.norm(half)
    # Use the swept chord, including the small yaw induced by a loaded
    # arm. Keep the same orientation requirement at both parking points.
    displacement = offset + 2 * radius * np.sin(angle / 2)
    return displacement.max() < 0.003 and max(angle[0], angle[-1]) < 0.003


def evaluate(route, data):
    ticks, targets, controls, stages = [], [], [], []
    effects = {}

    def fail(message):
        return dict(passed=False, failure=message, route=stages)

    error = _continuous(route, data)
    if error:
        return fail(error)
    if not _matches_reset(route, data):
        return fail("wrong_kitchen_reset")
    last_used = {}
    for index, segment in enumerate(route.segments):
        start, action, _ = segment
        end = start + action.steps
        frame = slice(start, end + 1)
        error = _undisturbed(route, data, action, frame, last_used)
        if error:
            return fail(error)
        local = route.local_data(data, segment)
        if isinstance(action, Crossing):
            moving = copy(route)
            moving.places = _scenery(route, data, start, moving)
            following = route.segments[index + 1][1]
            arrival = _arrival(route, local, moving, following.arm.base)
            if arrival is None:
                return fail("unverified_arrival_" + following.item)
            ticks.append(start + arrival)
            targets.append(following.item)
            offset, angle = _position_errors(route, following.arm.base, local["odometry"][-1:])
            stages.append(
                dict(
                    action="drive",
                    start=start,
                    end=end,
                    distance_m=float(abs(np.diff(route.drive.travel(local["q"]))).sum()),
                    turn_rad=float(abs(np.diff(local["odometry"][:, 2])).sum()),
                    parking_error_m=float(offset[0]),
                    parking_error_rad=float(angle[0]),
                )
            )
            continue
        name = route.sequence[index // 2]
        offset, angle = _position_errors(
            route, action.arm.base, data["odometry"][frame], route.drive.travel(local["q"])
        )
        if not _at_worktop(route, offset, angle):
            return fail("left_worktop_" + name)
        local["base_root"] = np.stack([route.drive.root(p) for p in data["odometry"][frame]])
        check = copy(action)
        check.places = _scenery(route, data, start, check)
        if name == "clear_two_mugs":
            # This arm holds its torso and wheels with active motors.
            if np.max(abs(local["q"][:, check.locked] - check.start[check.locked])) > 0.01:
                return fail("moved_during_clearing")
            check.locked = []
            check.model = route.model
        result = check.score(local)
        if not result["passed"]:
            return fail(name + "_" + result["failure"])
        for key in ("volume", "spray"):
            if hasattr(check, key):
                setattr(action, key, getattr(check, key))
        ticks.extend(start + int(t) for t in result["step_ticks"])
        targets.extend(route.targets(action, result))
        controls.extend(result.get("controls", ()))
        effects.update(result.get("effects", {}))
        stages.append(dict(action=name, start=start, end=end))
        for key in (*action.items, *action.bodies):
            last_used[key] = end
    if (
        len(targets) != len(ticks)
        or len(ticks) != len(ROUTES[route.action].steps)
        or set(targets) != set(route.items)
        or not np.all(np.diff(ticks) > 0)
        or not 0 < ticks[0] < ticks[-1] <= route.steps
    ):
        return fail("out_of_order")
    return dict(
        passed=True,
        failure=None,
        route=stages,
        step_ticks=ticks,
        step_targets=targets,
        controls=controls,
        effects=effects,
        appliance="kitchen",
        placement_error_m=result["placement_error_m"],
    )
