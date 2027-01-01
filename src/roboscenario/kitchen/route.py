"""One physical Mobile Panda, kitchen and object set for a sequence of worktops."""

from copy import copy
from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT
from .handle import HandleStation
from .layout import NoWorktopError
from .outcomes import _clear
from .rolling import RollingDrive
from .transfers import _frozen


def _wrap(yaw):
    return (yaw + np.pi) % (2 * np.pi) - np.pi


def _fold_distance(room, base, extended, carry):
    """Find room to swing the wrist past the worktop while folding or unfolding."""
    # Sample the arm segment in joint space. Only the chassis offset changes
    # between attempts. Back up a little farther if the hand sweeps a rim.
    q = np.linspace(extended, carry, 65)
    for distance in (0.32, 0.36, 0.40, 0.44):
        root = base.root.copy()
        root[:3, 3] += base.root[:3, 1] * distance
        roots = np.broadcast_to(root, (len(q), 4, 4))
        if _clear(room, dict(q=q, base_root=roots), moving=(), stride=1):
            return distance
    raise NoWorktopError("Insufficient aisle clearance to fold the arm")


def _connections(delta, initial, final):
    """Straight axle travel between two turns, in either driving direction."""
    distance = np.linalg.norm(delta)
    heading = np.arctan2(delta[0], -delta[1])
    for sign in (1, -1):
        angle = heading if sign == 1 else heading + np.pi
        yield ((_wrap(angle - initial), sign * distance), (_wrap(final - angle), 0.0))


def _aisle_paths(delta, initial, following):
    yield from _connections(delta, initial, following.yaw)
    # A long rectangular base can park next to a cabinet but clip it while
    # pivoting. Turn farther out in the aisle, then enter at a shallow angle.
    # In a narrow galley there may be no turning room on the far side
    # of the folding pose. Pivot closer to the worktop and reverse out.
    # Straighten before backing the last few centimetres to avoid sweeping
    # the rear corners through the cabinets on the opposite wall.
    entries = [(run, slope, 0.0) for run in (1.0, 0.75, 0.5) for slope in (0.15, -0.15)]
    entries.extend([(-0.4, 0.0, 0.0), (-0.36, 0.29, -0.06), (-0.36, -0.29, -0.06)])
    for run, slope, reverse in entries:
        entry = following.root[:2, :2] @ [slope * run, -run - reverse]
        heading = following.yaw + np.arctan(slope)
        for first, (turn, _) in _connections(delta - entry, initial, heading):
            travel = run * np.hypot(1.0, slope)
            yield first, (turn, travel), (_wrap(following.yaw - heading), reverse)


def _sweep_clear(room, carry, axle, yaw, path):
    """Sample the folded robot around its axle through each turn and straight."""
    poses = []
    for angle, distance in path:
        count = max(1, int(np.ceil(abs(angle) / 0.04)))
        poses.extend((*axle, a) for a in np.linspace(yaw, yaw + angle, count + 1))
        yaw += angle
        if distance:
            end = axle + distance * np.array([np.sin(yaw), -np.cos(yaw)])
            count = int(np.ceil(abs(distance) / 0.035))
            poses.extend((*xy, yaw) for xy in np.linspace(axle, end, count + 1)[1:])
            axle = end
    x, y, angles = np.array(poses).T
    roots = np.tile(np.eye(4), (len(poses), 1, 1))
    roots[:, 0, 0] = roots[:, 1, 1] = np.cos(angles)
    roots[:, 1, 0] = np.sin(angles)
    roots[:, 0, 1] = -roots[:, 1, 0]
    roots[:, :2, 3] = np.column_stack((x, y)) - roots[:, :2, :2] @ room.drive.axle[:2]
    q = np.broadcast_to(carry, (len(poses), len(carry)))
    return _clear(room, dict(q=q, base_root=roots), moving=(), stride=1)


class Crossing(HandleStation):
    """Retract, fold, roll between two axle poses and approach the next station."""

    sample_spacing = 1.0
    approach = 0.0

    def __init__(self, route, start, finish, previous, following, wheels):
        drive = route.drive
        self.arm, self.model, self.jaws = route.arm, route.model, route.jaws
        self.start = start.copy()
        self.start[:2] = 0
        path = [self.start]
        self.moves = []

        def move(pose):
            delta = abs(pose - path[-1])
            # The quintic's peak speed and acceleration are 1.875 and
            # 10/sqrt(3) times the corresponding unit scales. Limit both.
            # Even a low-speed turn can saturate a wheel on the loaded chassis.
            arc = (pose[:2] - path[-1][:2]) * drive.radius
            metres = abs(arc.mean())
            radians = abs(arc[1] - arc[0]) / drive.track
            duration = max(
                2.1 * np.max(delta / self.model.speed),
                np.sqrt(6 * metres / 0.9),
                np.sqrt(6 * radians / 3.25),
            )
            count = 25 * int(np.ceil(duration / (25 * DT)))
            self.moves.append((len(path), max(100, count), False))
            path.append(pose)

        def roll(distance, change):
            if abs(distance) + abs(change) < 1e-8:
                return
            pose = path[-1].copy()
            pose[:2] += ra.robots.wheel_angles(self.arm.base.asset, distance, change)
            move(pose)

        def fold(q):
            pose = q.copy()
            pose[:2] = path[-1][:2]
            move(pose)

        carry = self.arm.coordinates("carry")
        carry[self.jaws] = 0
        # Use fixed scenery for planning. Check actual loads and the measured
        # path, including turns and straight drives, separately in the scorer.
        room = copy(route)
        room.places = tuple(p for p in route.places if p.name not in route.bodies)
        retreat = _fold_distance(room, previous, self.start, carry)
        approach = _fold_distance(room, following, finish, carry)
        roll(-retreat, 0)
        fold(carry)
        a = previous.root @ [*drive.axle, 1]
        b = following.root @ [*drive.axle, 1]
        delta = b[:2] + following.root[:2, 1] * approach - a[:2] - previous.root[:2, 1] * retreat
        start_axle = a[:2] + previous.root[:2, 1] * retreat

        def cost(steps):
            turns, lengths = zip(*steps, strict=True)
            ticks = wheels + ra.robots.wheel_angles(
                self.arm.base.asset, sum(lengths) - retreat + approach, sum(turns)
            )
            # Keep the original preference between forward and reverse.
            # A reversing entry is a fallback for narrow aisles.
            return len(steps), lengths[1] < 0, sum(map(abs, turns)) + 0.02 * max(abs(ticks))

        def within_limits(steps):
            # Check intermediate turns as well as the final parking pose.
            low, high = self.model.limits[:2].T
            position = wheels + path[-1][:2]
            for angle, distance in (*steps, (0, approach)):
                turn = position + ra.robots.wheel_angles(self.arm.base.asset, 0, angle)
                position = turn + distance / drive.radius
                if np.any(np.minimum(turn, position) < low) or np.any(
                    np.maximum(turn, position) > high
                ):
                    return False
            return True

        options = sorted(_aisle_paths(delta, previous.yaw, following), key=cost)
        for steps in options:
            if within_limits(steps) and _sweep_clear(room, carry, start_axle, previous.yaw, steps):
                for angle, distance in steps:
                    roll(0, angle)
                    roll(distance, 0)
                break
        else:
            raise NoWorktopError("No clear turn into the next worktop")
        fold(finish)
        roll(approach, 0)
        move(path[-1])
        self.path = np.array(path)
        self.steps = sum(n for _, n, _ in self.moves)


class Route(HandleStation):
    """Combine station plans without resetting the robot, loads or fixtures."""

    component = None
    grip_n = 8.0

    def _layout(self):
        original = {p.name: p for p in ra.cooking_setup(ra.kitchen(**self.design["recipe"]).places)}
        layout = original.copy()
        replacements = {}
        for action in self.stops:
            local = {p.name: p for p in action.places}
            for name in original.keys() - local.keys():
                layout.pop(name, None)
            for name, place in local.items():
                if original.get(name) != place:
                    replacements[name] = place
        # A plan may clear a ledge that another explicitly equips with a
        # target. Place all task-specific replacements after clearing it.
        return layout | replacements

    def _build(self, stops, supports, bodies):
        self.stops = stops
        self.bodies = tuple(bodies)
        targets = [name for s in stops for name in s.items]
        self.items = tuple(dict.fromkeys([*targets, *self.bodies]))
        self.item = self.bodies[0]
        self.support = stops[0].support
        self.start = stops[0].start.copy()
        layout = self._layout()
        base = stops[-1].arm.base
        first = stops[0].arm.base
        base = replace(base, center=first.center, yaw=first.yaw)
        layout[base.name] = base
        self._mount(base)
        self.drive = RollingDrive(self.arm)
        banks = {s.component[0].name: s.component[0] for s in stops if s.component}
        self.fixtures = tuple(f"{p.name}.{j.name}" for p in banks.values() for j in p.asset.joints)
        contacts = [base, *banks.values()]
        for name in dict.fromkeys(supports):
            p = layout[name]
            contacts.append(replace(p, asset=_frozen(p.asset, {})))
        contacts.extend(layout[name] for name in self.bodies)
        self.places = tuple(layout.values())
        session = self.drive.arm.connect(
            contacts,
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
            fingertip=True,
            # Retain the solver's support impulses between ticks. Otherwise
            # tiny sliding errors accumulate while the robot works elsewhere.
            warm_start=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()
        self.steps = 0
        self.segments = []
        wheels = self.start[:2].copy()
        for index, stop in enumerate(stops):
            if index:
                previous = stops[index - 1]
                end = previous.path[previous.moves[-1][0]]
                crossing = Crossing(self, end, stop.start, previous.arm.base, stop.arm.base, wheels)
                wheels = self._append(crossing, wheels)
            wheels = self._append(stop, wheels)

    def _append(self, plan, wheels):
        origin = wheels - plan.start[:2]
        limits = self.model.limits[:2]
        positions = plan.path[:, :2] + origin
        if np.any(positions < limits[:, 0]) or np.any(positions > limits[:, 1]):
            raise NoWorktopError("Route exceeds the available wheel travel")
        self.segments.append((self.steps, plan, origin))
        self.steps += plan.steps
        return positions[plan.moves[-1][0]]

    def teacher(self, grip_n, stationary=False):
        for tick, plan, origin in self.segments:
            controller = copy(plan)
            controller.world, controller.drive = self.world, self.drive
            controller.wheel_origin = origin
            controller.model = self.model
            if hasattr(controller, "locked"):
                controller.locked = []
            if stationary:
                controller = copy(self)
                controller.wheel_origin = np.zeros(2)
                controller.path = np.stack([self.start] * 2)
                controller.approach = 0
                yield from HandleStation.teacher(controller, grip_n, True)
                return
            yield from controller.teacher(min(grip_n, getattr(plan, "grip_n", grip_n)))

    def local_data(self, data, segment):
        start, action, origin = segment
        frame = slice(start, start + action.steps + 1)
        out = dict(
            q=data["q"][frame].copy(),
            v=data["v"][frame],
            effort=data["effort"][start : start + action.steps],
            time_s=np.arange(action.steps + 1) * DT,
            contact_n=data["contact_n"][frame],
        )
        out["q"][:, :2] -= origin
        if isinstance(action, Crossing):
            out["odometry"] = data["odometry"][frame]
            return out
        columns = [self.items.index(k) for k in action.items]
        out["jaw_n"] = data["jaw_n"][frame][:, columns]
        bodies = [self.bodies.index(k) for k in action.bodies]
        for field in ("position", "rotation", "velocity", "angular_momentum", "support_n"):
            out[field] = data[field][frame][:, bodies]
        if action.component:
            bank, joint = action.component
            keys = [
                self.fixtures.index(f"{bank.name}.{j.name}")
                for j in bank.asset.joints
                if j != joint
            ]
            out["travel"] = data["fixture_q"][frame, self.fixtures.index(action.item)]
            out["other_drawers"] = data["fixture_q"][frame][:, keys]
        if hasattr(action, "push_edge"):
            out["edge_n"] = data["edge_n"][frame]
        return out
