"""Straight, no-slip wheel drive coupled to a Mobile Panda arm in the contact solver."""

from dataclasses import dataclass, replace

import numpy as np
from roboassets.robots import wheel_angles
from robophysics.mechanisms import JointCoupling


class StraightDrive:
    """Two actuated wheels and one passive fore-aft coordinate, without steering."""

    def __init__(self, arm):
        model = arm.physics
        self.wheels = [model.joint_names.index(side + "_wheel") for side in ("left", "right")]
        self.radius = 1 / wheel_angles(arm.base.asset, 1.0)[0]
        # Keep the robot's native joint order. The added translation carries the
        # mass of the base and every descendant, and has no external actuator.
        slide = len(model.joint_names)
        joint = model.arm.joint.copy()
        joint[model.body_names.index("base")] = slide
        tree = model.arm._replace(
            joint=joint,
            axis=np.vstack((model.arm.axis, [0, -1, 0])),
            armature=np.append(model.arm.armature, 0.0),
            damping=np.append(model.arm.damping, 0.0),
            slide=np.append(model.arm.slide, True),
        )
        physics = replace(
            model,
            arm=tree,
            joint_names=(*model.joint_names, "base_travel"),
            limits=np.vstack((model.limits, model.limits[self.wheels[0]] * self.radius)),
            speed=np.append(model.speed, min(model.speed[self.wheels]) * self.radius),
            effort=np.append(model.effort, 0.0),
            frictionloss=np.append(model.frictionloss, 0.0),
            couplings=tuple(JointCoupling(slide, wheel, 1 / self.radius) for wheel in self.wheels),
        )
        self.arm = replace(arm, physics=physics)

    def travel(self, q):
        return np.mean(q[..., self.wheels], axis=-1) * self.radius

    def reference(self, q):
        return np.append(q, self.travel(q))

    def torques(self, effort):
        # Virtual work: the passive longitudinal force is shared between
        # both wheel motors as torque at the tire radius.
        result = effort[:-1].copy()
        result[self.wheels] += effort[-1] * self.radius / 2
        return result

    def relative_pose(self, q):
        pose = np.eye(4)
        pose[1, 3] = -self.travel(q)
        return pose

    def root(self, q):
        return self.arm.base.root @ self.relative_pose(q)


@dataclass
class DrivenRig:
    """Apply measured chassis travel to every link in the native asset viewer."""

    rig: object
    relative: np.ndarray

    @property
    def asset(self):
        return self.rig.asset

    @property
    def joints(self):
        return self.rig.joints

    def transforms(self, positions):
        return {k: self.relative @ t for k, t in self.rig.transforms(positions).items()}
