"""Wheel-powered planar motion for a Mobile Panda visiting multiple worktops."""

from dataclasses import replace

import numpy as np
from roboassets.robots import wheel_angles
from robophysics.arm import dynamics
from robophysics.mechanisms import DifferentialDrive


class RollingDrive:
    """Insert three passive coordinates above the native base, at the drive axle."""

    passive = 3

    def __init__(self, arm):
        model = arm.physics
        if model.body_names[:2] != ("world", "base") or model.arm.joint[1] != -1:
            raise ValueError("Expected a parked mobile base")
        self.wheels = [model.joint_names.index(s + "_wheel") for s in ("left", "right")]
        self.radius = 1 / wheel_angles(arm.base.asset, 1.0)[0]
        self.track = 2 * self.radius * wheel_angles(arm.base.asset, 0, 1.0)[1]
        sites = arm.rig.interaction_points()
        self.axle = (sites["left_axle"] + sites["right_axle"]) / 2
        self.axle[2] = 0
        tree = model.arm
        count = len(model.joint_names)
        origin = arm.base.root @ [*self.axle, 1]
        # The slides use axes of the initial mounting frame. Only the third
        # link rotates. Keep all masses and motor indices on their native links.
        tree = tree._replace(
            parent=np.r_[0, 0, 1, 2, tree.parent[1:] + 3],
            joint=np.r_[-1, count : count + 3, tree.joint[1:]],
            offset=np.vstack(
                [tree.offset[0], origin[:3], np.zeros((2, 3)), -self.axle, tree.offset[2:]]
            ),
            rotation=np.concatenate([tree.rotation[:2], [np.eye(3)] * 3, tree.rotation[2:]]),
            com=np.vstack([tree.com[0], np.zeros((3, 3)), tree.com[1:]]),
            mass=np.r_[tree.mass[0], np.zeros(3), tree.mass[1:]],
            inertia=np.concatenate([tree.inertia[:1], np.zeros((3, 3, 3)), tree.inertia[1:]]),
            axis=np.vstack([tree.axis, np.eye(3)]),
            armature=np.r_[tree.armature, np.zeros(3)],
            damping=np.r_[tree.damping, np.zeros(3)],
            slide=np.r_[tree.slide, True, True, False],
        )
        constraint = DifferentialDrive(
            count, count + 1, count + 2, *self.wheels, self.radius, self.track, heading=-np.pi / 2
        )
        passive_names = ("axle_x", "axle_y", "chassis_yaw")
        speed = min(model.speed[self.wheels]) * self.radius
        physics = replace(
            model,
            arm=tree,
            body_names=("world", *passive_names, *model.body_names[1:]),
            joint_names=(*model.joint_names, *passive_names),
            limits=np.vstack([model.limits, [[-100, 100]] * 3]),
            speed=np.r_[model.speed, speed, speed, 2 * speed / self.track],
            effort=np.r_[model.effort, np.zeros(3)],
            frictionloss=np.r_[model.frictionloss, np.zeros(3)],
            couplings=(*model.couplings, constraint),
        )
        self.arm = replace(arm, physics=physics)

    def travel(self, q):
        return np.mean(q[..., self.wheels], axis=-1) * self.radius

    def relative_pose(self, odometry):
        x, y, yaw = odometry
        c, s = np.cos(yaw), np.sin(yaw)
        pose = np.eye(4)
        pose[:2, :2] = [[c, -s], [s, c]]
        pose[:2, 3] = [x, y] + self.axle[:2] - pose[:2, :2] @ self.axle[:2]
        return pose

    def root(self, odometry):
        return self.arm.base.root @ self.relative_pose(odometry)

    def validate(self, q, odometry):
        """Check each measured step against the no-slip wheel constraint."""
        if odometry.shape != (len(q), 3) or not len(q):
            raise ValueError("Expected an axle pose at every tick")
        delta = np.diff(q[:, self.wheels], axis=0) * self.radius
        d = delta.mean(axis=1)
        yaw = odometry[:-1, 2]
        expected = np.column_stack(
            (d * np.sin(yaw), -d * np.cos(yaw), (delta[:, 1] - delta[:, 0]) / self.track)
        )
        if not np.allclose(odometry[0], 0, atol=1e-8) or not np.allclose(
            np.diff(odometry, axis=0), expected, rtol=0, atol=2e-7
        ):
            raise ValueError("Wheel motion and axle odometry disagree")

    def torques(self, q, v, ref, rate):
        """Project the planar loads back to the two physical wheel motors."""
        a = 85**2 * (ref - q[:-3]) + 170 * (rate - v[:-3])
        c, s = np.cos(q[-1]), np.sin(q[-1])
        jac = self.radius * np.array(
            [[s / 2, s / 2], [-c / 2, -c / 2], [-1 / self.track, 1 / self.track]]
        )
        change = self.travel(v) * v[-1] * np.array([c, s, 0])
        passive = jac @ a[self.wheels] + change
        mass, bias, *_ = dynamics(self.arm.physics.arm, q, v)
        effort = bias + mass @ np.r_[a, passive]
        effort[self.wheels] += jac.T @ effort[-3:]
        return effort[:-3]
