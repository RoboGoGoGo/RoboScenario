"""Shared wrist inverse kinematics and contact control for pulls and door handles."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from ..asset_arm import bind_site, mount_tree
from . import DT
from .station import track

STEP = 0.01


def pad_reach(arm):
    # Keep a pair of pad probes on the flat face of the narrow pull.
    rest = arm.rig.poses["carry"]
    contacts = arm.rig.interaction_points(rest)
    reach = arm.rig.site_frames(rest)["wrist"][2, 3] - contacts["left_contact"][2]
    return reach + 0.007


def solve_path(arm, pose, angles, goals):
    joints = [f"joint{i}" for i in range(1, 8)]
    site = bind_site(arm.rig, "wrist")

    def wrist(q):
        return site(dict(pose, **dict(zip(joints, q, strict=True))))[:3].ravel()

    path = []
    for goal in goals:
        for _ in range(14):
            start = wrist(angles)
            residual = goal.ravel() - start
            if np.linalg.norm(residual) < 1e-8:
                break
            jac = np.column_stack(
                [(wrist(angles + axis) - start) * 1e6 for axis in np.eye(7) * 1e-6]
            )
            angles += np.linalg.lstsq(jac, residual, rcond=1e-6)[0]
        else:
            raise ValueError("Handle beyond working reach")
        path.append(arm.coordinates(dict(pose, **dict(zip(joints, angles, strict=True)))))
    return np.array(path)


class HandleStation:
    """Track a sampled wrist path and let the simulator drive the selected joint."""

    destination = None
    sample_spacing = STEP

    def _mount(self, base):
        self.arm = mount_tree(
            base, replace(ra.robots.load_robot("mobile_panda"), asset=base.asset), parked=True
        )
        self.model = self.arm.physics
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]

    def _connect(self, contents, *, fingertip=False):
        base = self.arm.base
        bank, _ = self.component
        self.bodies = tuple(p.name for p in contents)
        session = self.arm.connect(
            [base, bank, *contents],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            fingertip=fingertip,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()
        if self.closing:
            self.initial["state"][self.world.key(self.item, "q")] = self.opening
            self.world.restore(self.initial)

    def _reference(self, distance, speed):
        s = distance / self.sample_spacing
        k = max(0, min(int(s), len(self.path) - 2))
        delta = self.path[k + 1] - self.path[k]
        return self.path[k] + (s - k) * delta, (speed / self.sample_spacing) * delta

    def teacher(self, grip_n, stationary=False, *, moves=None):
        start = self.approach
        if stationary:
            moves = [(start, self.steps, False)]
        elif moves is None:
            moves = self.moves
        for end, n, grasp in moves:
            for i in range(1, n + 1):
                u = i / n
                distance = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                speed = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                ref, rate = self._reference(distance, speed)
                yield track(self, ref, rate, grip_n if grasp else None)
            start = end
