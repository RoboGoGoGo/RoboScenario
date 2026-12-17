"""Effort-controlled transfers of two independent relays with a RoboAssets SCARA."""

from itertools import product

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from .asset_arm import fixed_arm

SIDES = ("left", "right")
GOALS = {
    f"{item}-{dest}": f"Move the {item} relay to the {dest} target."
    for item, dest in product(SIDES, repeat=2)
} | {"hold": "Keep the arm still and leave both relays in place."}
DT = 0.004
# Approach, lower, grasp, lift, transfer, lower, release, retract, settle.
PHASES = (125, 180, 90, 180, 250, 180, 90, 180, 50)
STEPS = sum(PHASES)


def score(goal, targets, data):
    """Read object motion and contact reactions independently of the controller."""
    if goal not in GOALS:
        raise ValueError(f"Unknown SCARA goal {goal!r}")
    if not all(
        np.isfinite(a).all() and len(a) == (STEPS if key == "effort" else STEPS + 1)
        for key, a in data.items()
    ):
        raise ValueError("Expected a complete finite relay trajectory")
    xyz = data["position"]
    shift = np.linalg.norm(xyz - xyz[0], axis=-1)
    turn = np.linalg.norm(data["rotation"] - data["rotation"][0], axis=(-2, -1))
    still = (shift.max(axis=0) <= 0.002) & (turn.max(axis=0) <= 0.05)
    forces = data["jaw_force_n"]
    if goal == "hold":
        drift = float(abs(data["q"] - data["q"][0]).max())
        passed = bool(drift <= 0.002 and still.all() and forces.max() < 0.05)
        return {
            "passed": passed,
            "failure": None if passed else "moved",
            "max_joint_change": drift,
            "max_shift_m": float(shift.max()),
        }
    item, dest = goal.split("-")
    i = SIDES.index(item)
    lift = xyz[:, i, 2] - xyz[0, i, 2]
    both = (forces[:, i] > 0.05).all(axis=1)
    lifted = (lift >= 0.08) & both
    error = np.linalg.norm(xyz[:, i, :2] - targets[dest], axis=1)
    tail = slice(-25, None)  # A 100 ms resting window.
    speed = np.linalg.norm(data["velocity"][tail, i], axis=1)
    failure = None
    if not still[1 - i]:
        failure = "disturbed_other"
    elif not np.lib.stride_tricks.sliding_window_view(lifted, 25).all(axis=1).any():
        failure = "no_grasped_lift"
    elif error[tail].max() > 0.015:
        failure = "missed_destination"
    elif forces[tail, i].max() > 0.05 or data["table_force_n"][tail, i].sum() <= 0:
        failure = "not_released"
    elif (
        abs(lift[tail]).max() > 0.002
        or speed.max() > 0.01
        or np.linalg.norm(data["rotation"][tail, i] - data["rotation"][-1, i], axis=(-2, -1)).max()
        > 0.01
    ):
        failure = "not_settled"
    return {
        "passed": failure is None,
        "failure": failure,
        "lift_m": float(lift.max()),
        "lift_with_grip_s": float(lifted.sum() * DT),
        "target_error_m": float(error[-1]),
        "other_shift_m": float(shift[:, 1 - i].max()),
        "rest_speed_m_s": float(speed.max()),
    }


class RelayBench:
    """One resettable bench. Only fingertip spheres contact the relays and tabletop."""

    def __init__(self):
        self.table = ra.Place("bench", ra.load("table"))
        self.arm = fixed_arm("scara_pick_robot", center=(0, 0, self.table.bounds[1, 2]))
        self.sources = {"left": {}, "right": {"elbow": 0.46, "wrist": -0.46}}
        self.destinations = {
            "left": self.arm.rig.poses["transfer"],
            "right": {"shoulder": 0.65, "elbow": 0.1, "wrist": np.pi / 2 - 0.75},
        }
        self.targets = {
            k: self.arm.points(pose)["flange"][:2].tolist() for k, pose in self.destinations.items()
        }
        relay = ra.load("relay_cube", fidelity="L1")
        self.objects = tuple(
            self.table.on("top", name, relay, offset=self.arm.points(pose)["flange"][:2])
            for name, pose in self.sources.items()
        )
        model = self.arm.physics
        self.world = ra.make_world(
            [self.table, *self.objects],
            arm=model.arm,
            spheres=self.arm.finger_contacts(),
            limits=model.limits,
            speed_limits=model.speed,
            frictionloss=model.frictionloss,
            dt=DT,
            iterations=24,
        )
        self.initial = self.world.state_dict()
        self.jaws = [model.joint_names.index(side + "_jaw") for side in SIDES]

    def _setpoints(self, goal):
        if goal == "hold":
            rest = self.arm.coordinates({})
            for _ in range(STEPS):
                yield rest, rest, False
            return
        item, dest = goal.split("-")
        source, target = self.sources[item], self.destinations[dest]
        waypoints = (
            (source, 0.002, False),
            (source, 0.122, False),
            (source, 0.122, True),
            (source, 0.002, True),
            (target, 0.002, True),
            (target, 0.119, True),
            (target, 0.119, False),
            (target, 0.002, False),
            (target, 0.002, False),
        )
        start = self.arm.coordinates({})
        for (pose, quill, grasp), steps in zip(waypoints, PHASES, strict=True):
            jaw = 0.027 if grasp else 0.0
            end = self.arm.coordinates(dict(pose, quill=quill, left_jaw=jaw, right_jaw=jaw))
            for k in range(1, steps + 1):
                u = k / steps
                fraction = u**3 * (10 - 15 * u + 6 * u * u)
                rate = 30 * u * u * (1 - u) ** 2 / (steps * DT)
                yield start + (end - start) * fraction, (end - start) * rate, grasp
            start = end

    def _script(self, goal, grip_n, trace=None):
        """Privileged feedback using joint state, mass matrix and gravity compensation."""
        model = self.arm.physics
        for step, (ref, rate, grasp) in enumerate(self._setpoints(goal)):
            if trace is None:
                obs = self.world.observe()
                q, v = obs["arm.q"], obs["arm.v"]
            else:
                q, v = trace["q"][step], trace["v"][step]
            mass, bias, _, _ = dynamics(model.arm, q, v)
            gain = 85.0
            effort = bias + mass @ (gain**2 * (ref - q) + 2 * gain * (rate - v))
            if grasp:
                effort[self.jaws] = np.minimum(effort[self.jaws], grip_n)
            yield np.clip(effort, -model.effort, model.effort)

    def check_script(self, goal, grip_n, trace):
        """Recompute teacher actions from the states preceding each recorded effort."""
        if isinstance(grip_n, bool) or not 0 <= grip_n <= min(self.arm.physics.effort[self.jaws]):
            raise ValueError("Invalid scripted grip")
        expected = np.stack(list(self._script(goal, grip_n, trace)))
        if not np.array_equal(expected, trace["effort"]):
            raise ValueError("Recorded efforts differ from the declared controller")

    def execute(self, goal, *, grip_n=None, efforts=None):
        """Reset, execute once and return the outcome and synchronized state/action arrays."""
        if goal not in GOALS:
            raise ValueError(f"Unknown SCARA goal {goal!r}")
        model = self.arm.physics
        if efforts is None:
            grip_n = 3.0 if grip_n is None else grip_n
            if isinstance(grip_n, bool) or not 0 <= grip_n <= min(model.effort[self.jaws]):
                raise ValueError("Expected a grip force within the jaw limits")
            controls = self._script(goal, grip_n)
        else:
            controls = np.asarray(efforts)
            if (
                grip_n is not None
                or controls.shape != (STEPS, len(model.joint_names))
                or controls.dtype.kind not in "fiu"
                or not np.isfinite(controls).all()
                or (np.abs(controls.astype(float)) > model.effort).any()
            ):
                raise ValueError("Expected one finite, effort-limited action per step")
        initial = self.world.reset()
        if self.world.state_dict() != self.initial:
            raise ValueError("Relay bench reset did not restore the full state")
        states = [initial]
        jaw = np.zeros((STEPS + 1, 2, 2))
        table = np.zeros((STEPS + 1, 2))
        for tick, action in enumerate(controls, 1):
            states.append(self.world.step({"arm.effort": action}))
            for hit in self.world.contacts:
                if hit.body is None:
                    continue
                if hit.sphere is not None:
                    jaw[tick, hit.body, hit.sphere // 4] += abs(hit.impulse @ hit.normal) / DT
                elif hit.fixed is not None:
                    table[tick, hit.body] += hit.impulse[2] / DT
        data = {
            "time_s": np.arange(STEPS + 1) * DT,
            "q": np.stack([s["arm.q"] for s in states]),
            "v": np.stack([s["arm.v"] for s in states]),
            "effort": np.stack([s["arm.effort"] for s in states[1:]]),
            "jaw_force_n": jaw,
            "table_force_n": table,
        }
        for field in ("position", "rotation", "velocity", "angular_momentum"):
            keys = [self.world.key(p.name + ".body", field) for p in self.objects]
            data[field] = np.array([[s[key] for key in keys] for s in states])
        return score(goal, self.targets, data), data
