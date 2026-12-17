"""Test independent cargo in the translating frame of a straight-moving carrier."""

from dataclasses import replace
from math import radians

import numpy as np
import roboassets as ra
from roboassets.robots import wheel_angles

from .mobile import WAIT_GAP_M

SHIFT_M = 0.02
TILT_RAD = radians(5)
SPEED_M_S = 0.02


def _carrier_world(lane, dt):
    if not lane.cargo or not all(p.asset.movable for p in lane.cargo):
        raise ValueError("Expected independent movable cargo")
    robot = lane.robot
    if not robot.asset.compound:
        raise ValueError("Expected a carrier with detailed box geometry")
    # Fix the original compound members in the accelerating frame. The coarse
    # body proxy would otherwise fill the empty space between the shelves.
    parts = tuple(replace(p, link="fixed", collision=True) for p in robot.asset.parts if p.visible)
    carrier = replace(robot, asset=ra.Asset(robot.asset.name, parts))
    return ra.make_world((carrier, *lane.cargo), dt=dt, iterations=12)


class TrayExperiment:
    """Prescribe base motion and solve rigid payload contact, gravity and friction."""

    def __init__(self, lane, *, hz=100):
        if type(hz) is not int or hz not in (100, 200):
            raise ValueError("Use a 100 or 200 Hz payload simulation")
        self.lane = lane
        self.hz = hz
        self.world = _carrier_world(lane, 1 / hz)
        self.initial = self.world.state_dict()
        self.bodies = {p.name: self.world.aliases[p.name + ".body"] for p in lane.cargo}
        self.masses = np.array(
            [next(p.mass for p in item.asset.parts if p.collision) for item in lane.cargo]
        )
        if list(self.bodies.values()) != [f"body.{i}" for i in range(len(lane.cargo))]:
            raise ValueError("Payload body order changed")

    def script(self, goal, *, abrupt=False):
        """Equal cruise speed and travel for both dock commands. Allow 300 ms to settle."""
        if goal not in ("dock", "wait", "hold") or (abrupt and goal != "dock"):
            raise ValueError("Expected dock, wait or hold, with abrupt braking only for dock")
        distance = {
            "dock": self.lane.distance_m,
            "wait": self.lane.distance_m - WAIT_GAP_M,
            "hold": 0.0,
        }[goal]
        # Integrate a linear velocity ramp by sampling the middle of each tick.
        # Shorten the total motion when braking faster so both profiles cover
        # exactly three seconds of travel at the same equivalent cruise speed.
        brake = 0.06 if abrupt else 1.0
        end = 4 - (1 - brake) / 2
        t = (np.arange(43 * self.hz // 10) + 0.5) / self.hz
        speed = np.clip(np.minimum(t, (end - t) / brake), 0, 1)
        angles = wheel_angles(self.lane.robot.asset, -distance)
        return speed[:, None] / (3 * self.hz) * angles

    def execute(self, goal, actions):
        run = self.lane.execute(goal, actions)
        dt = self.world.dt
        velocity = np.diff(run["centers_m"], axis=0) / dt
        if np.linalg.norm(velocity[-1]) > 1e-9:
            raise ValueError("Finish a payload trial at rest")
        acceleration = np.diff(velocity, axis=0, prepend=np.zeros((1, 3))) / dt
        self.world.reset()
        start = self.world.state_dict()
        if start != self.initial:
            raise ValueError("Payload reset did not restore the full state")
        samples = [self.world.observe()]
        impulses = np.zeros((len(actions), len(self.bodies)))
        for i, a in enumerate(acceleration):
            # Straight motion with constant heading has no rotating-frame terms.
            # The only inertial load on each free body is minus its mass times
            # the measured base acceleration. No pose is imposed on the cargo.
            samples.append(self.world.step({"forces": -self.masses[:, None] * a}))
            for hit in self.world.contacts:
                if hit.other is None and hit.body is not None:
                    impulses[i, hit.body] += hit.impulse[2]

        items = {}
        for i, (name, body) in enumerate(self.bodies.items()):
            position = np.stack([s[body + ".position"] for s in samples])
            rotation = np.stack([s[body + ".rotation"] for s in samples])
            speed = np.stack([s[body + ".velocity"] for s in samples])
            shift = float(np.linalg.norm(position - position[0], axis=1).max())
            cosine = rotation[:, 2] @ rotation[0, 2]
            tilt = float(np.arccos(np.clip(cosine, -1, 1)).max())
            final_speed = float(np.linalg.norm(speed[-1]))
            supported = bool(impulses[-self.hz // 20 :, i].sum() > 0)
            items[name] = {
                "mass_kg": float(self.masses[i]),
                "peak_shift_m": shift,
                "peak_tilt_rad": tilt,
                "final_speed_m_s": final_speed,
                "supported": supported,
                "passed": shift <= SHIFT_M
                and tilt <= TILT_RAD
                and final_speed <= SPEED_M_S
                and supported,
                "position_m": position.tolist(),
                "rotation": rotation.tolist(),
                "velocity_m_s": speed.tolist(),
                "support_impulse_z_ns": impulses[:, i].tolist(),
            }
        run["alignment_passed"] = run["passed"]
        run["payload"] = {
            "dt_s": dt,
            "initial": start,
            "frame": "world_axes_translating_with_carrier",
            "base_acceleration_m_s2": acceleration.tolist(),
            "peak_speed_m_s": float(np.linalg.norm(velocity, axis=1).max()),
            "peak_acceleration_m_s2": float(np.linalg.norm(acceleration, axis=1).max()),
            "limits": {"shift_m": SHIFT_M, "tilt_rad": TILT_RAD, "speed_m_s": SPEED_M_S},
            "items": items,
        }
        if not all(p["passed"] for p in items.values()):
            run["passed"] = False
            run["failure"] = run["failure"] or "unstable_payload"
        return run
