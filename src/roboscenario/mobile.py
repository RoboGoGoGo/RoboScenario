"""Straight approaches to RoboAssets docks, with geometric checks on wheel commands."""

from dataclasses import dataclass, field

import numpy as np
import roboassets as ra
from roboassets.flooring import FLOORS
from roboassets.robots import dock_robot, drive, wheel_angles

from .asset_inputs import approaches
from .asset_room import FurnishedRoom

TOLERANCE_M = 0.002
WAIT_GAP_M = 0.1
GOALS = ("dock", "wait", "hold")
_EPS = 1e-8


def _boxes(place, basis):
    """Conservative member bounds in the lane frame, excluding coarse body proxies."""
    rotation = basis @ place.root[:3, :3]
    members = [
        p for p in place.asset.parts if p.visible or (p.collision and not place.asset.movable)
    ]
    centers = np.asarray([p.center for p in members]) @ rotation.T + basis @ place.center
    halves = np.asarray([p.half for p in members]) @ abs(rotation).T
    return centers - halves, centers + halves


def _check_lane(room, robot, cargo, length):
    # Translation is along local +Y. Each member sweeps the full interval between
    # its endpoints, even when a caller supplies only a single wheel increment.
    basis = robot.root[:3, :3].T
    moving = {p.name for p in (robot, *cargo)}
    obstacles = {p.name: _boxes(p, basis) for p in room.places if p.name not in moving}
    floors = [p for p in room.places if p.asset.name in FLOORS]
    if len(floors) != 1:
        raise ValueError("Expected a single floor for the approach")
    floor = floors[0]
    floor_lo, floor_hi = obstacles[floor.name]
    lo, hi = floor_lo.min(axis=0), floor_hi.max(axis=0)
    loaded = {}
    for p in (robot, *cargo):
        left, right = _boxes(p, basis)
        for name, (a, b) in loaded.items():
            overlap = np.minimum(right[:, None], b) - np.maximum(left[:, None], a)
            if (overlap > _EPS).all(axis=2).any():
                raise ValueError(f"{p.name} intersects {name}")
            if name == robot.name:
                supported = (overlap[:, :, :2] > _EPS).all(axis=2)
                if not (supported & (abs(left[:, None, 2] - b[:, 2]) <= _EPS)).any():
                    raise ValueError(f"{p.name} is unsupported on {robot.name}")
        loaded[p.name] = left, right.copy()
        right[:, 1] += length
        if p is robot and (
            abs(left[:, 2].min() - hi[2]) > _EPS
            or (left[:, :2] < lo[:2] - _EPS).any()
            or (right[:, :2] > hi[:2] + _EPS).any()
        ):
            raise ValueError(f"{p.name} leaves the supported floor")
        for name, (a, b) in obstacles.items():
            if (right.max(axis=0) <= a.min(axis=0) + _EPS).any() or (
                b.max(axis=0) <= left.min(axis=0) + _EPS
            ).any():
                continue
            overlap = np.minimum(right[:, None], b) - np.maximum(left[:, None], a)
            if (overlap > _EPS).all(axis=2).any():
                raise ValueError(f"Blocked approach for {p.name} at {name}")


def _terminal_gaps(robot, dock):
    """Measure each pad face against its own contact along the dock's outward normal."""
    pads = {p.name: p for p in robot.asset.parts}
    contacts = dock.interaction_points()
    gaps = {}
    for pole in ("positive", "negative"):
        pad = pads[pole + "_pad"]
        center = pad.center + pad.half * (0, 1, 0)
        point = (robot.root @ np.r_[center, 1])[:3]
        gaps[pole] = float((contacts[pole] - point) @ dock.root[:3, 1])
    return gaps


@dataclass(frozen=True)
class Lane:
    """One authored robot, its payload and its own station in a furnished room."""

    room: FurnishedRoom
    robot: ra.Place
    dock: ra.Place
    cargo: tuple[ra.Place, ...] = ()
    distance_m: float = field(init=False)

    def __post_init__(self):
        actors = (self.robot, self.dock, *self.cargo)
        if len({p.name for p in actors}) != len(actors) or any(
            p not in self.room.places for p in actors
        ):
            raise ValueError("Choose distinct instances in the supplied room")
        wheel_angles(self.robot.asset, 0)
        target = dock_robot(self.robot, self.dock)
        delta = self.robot.root[:3, :3].T @ np.subtract(target.center, self.robot.center)
        if (
            not np.allclose(target.root[:3, :3], self.robot.root[:3, :3], atol=_EPS, rtol=0)
            or abs(delta[0]) > _EPS
            or abs(delta[2]) > _EPS
            or delta[1] <= WAIT_GAP_M + TOLERANCE_M
        ):
            raise ValueError(
                f"Expected an aligned approach with over 10.2 cm clearance for {self.robot.name}"
            )
        object.__setattr__(self, "distance_m", float(delta[1]))
        _check_lane(self.room, self.robot, self.cargo, self.distance_m)

    def instruction(self, goal):
        if goal == "dock":
            return f"Back {self.robot.name} up to {self.dock.name}."
        if goal == "wait":
            return f"Stop {self.robot.name} 10 cm short of {self.dock.name}."
        if goal == "hold":
            return f"Keep {self.robot.name} still."
        raise ValueError(f"Unknown goal {goal!r}")

    def script(self, goal, *, steps=80):
        """A privileged reference controller with a smooth start and stop."""
        self.instruction(goal)
        if type(steps) is not int or not 1 <= steps <= 10000:
            raise ValueError("Expected 1 to 10000 steps")
        distance = {"dock": self.distance_m, "wait": self.distance_m - WAIT_GAP_M, "hold": 0.0}[
            goal
        ]
        u = np.linspace(0.0, 1.0, steps + 1)
        fraction = u**3 * (10 - 15 * u + 6 * u**2)
        return np.diff(fraction)[:, None] * wheel_angles(self.robot.asset, -distance)

    def execute(self, goal, actions):
        """Integrate signed wheel radians. Only equal wheel increments stay in this lane."""
        instruction = self.instruction(goal)
        actions = np.asarray(actions)
        if (
            actions.ndim != 2
            or actions.shape[1] != 2
            or not 1 <= len(actions) <= 10000
            or actions.dtype.kind not in "iuf"
            or not np.isfinite(actions).all()
            or not np.array_equal(actions[:, 0], actions[:, 1])
        ):
            raise ValueError("Expected 1 to 10000 pairs of equal, finite wheel increments")
        actions = actions.astype(float)
        pose = self.robot
        centers = [pose.center]
        for left, right in actions:
            pose = drive(pose, left, right)
            centers.append(pose.center)
        progress = (np.asarray(centers) - self.robot.center) @ self.robot.root[:3, 1]
        gaps = _terminal_gaps(pose, self.dock)
        peak = float(abs(progress).max())
        error = (
            peak
            if goal == "hold"
            else max(
                abs(value - (WAIT_GAP_M if goal == "wait" else 0.0)) for value in gaps.values()
            )
        )
        reason = None
        if progress.min() < -_EPS or progress.max() > self.distance_m + _EPS:
            reason = "outside_lane"
        elif goal == "wait" and progress.max() > self.distance_m - WAIT_GAP_M + TOLERANCE_M:
            reason = "overshot_wait"
        elif error > TOLERANCE_M:
            reason = "moved" if goal == "hold" else "missed_target"
        return {
            "goal": goal,
            "instruction": instruction,
            "wheel_radians": actions.tolist(),
            "centers_m": [list(x) for x in centers],
            "yaw_rad": self.robot.yaw,
            "terminal_gaps_m": gaps,
            "peak_travel_m": peak,
            "error_m": error,
            "passed": reason is None,
            "failure": reason,
        }


def lanes(room):
    """Bind the published participants to each available docking lane."""
    for robot, station, cargo in approaches(room):
        yield Lane(room, robot, station, cargo)
