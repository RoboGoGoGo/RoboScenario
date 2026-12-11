"""Private Cartesian rover controls using only existing native actuators."""

import math

import numpy as np

from .material_collision_geometry import update_collision_geometry
from .material_robot_ik import robot_overlaps, rotation_increment, solve_cartesian
from .material_rover_scene import MaterialRover


class CartesianMaterialRover(MaterialRover):
    def __init__(self, scene, **placement):
        super().__init__(scene, **placement)
        self.arm_indices = [
            i
            for i, (a, *_) in enumerate(self.arm)
            if self.model.actuator(a).name.startswith("robot0_torq_")
        ]
        self.joints = [
            self.model.joint(int(self.model.actuator_trnid[self.arm[i][0], 0])).name
            for i in self.arm_indices
        ]
        self.site = self.model.site("gripper0_right_grip_site").id
        self.base = self.model.body("mobilebase0_base").id
        self.desired_position = None
        self.desired_orientation = None
        self.finger_opening = 0.04
        self.last_plan = None
        self.last_drive = None
        self.drive_scratch = self.mj.MjData(self.model)

    def plan_drive(self, drive, duration):
        """Convert base-relative input to native slide axes; check a short coast."""
        yaw_joint = self.model.joint("mobilebase0_joint_mobile_yaw")
        yaw = float(self.data.qpos[int(yaw_joint.qposadr[0])])
        c, s = math.cos(yaw), math.sin(yaw)
        velocity = np.r_[np.array([[c, -s], [s, c]]) @ drive[:2], drive[2]]
        qids = [
            int(self.model.jnt_qposadr[int(self.model.actuator_trnid[a, 0])]) for a in self.drive
        ]
        floor = self.model.geom("floor").id
        low = self.data.geom_xpos[floor, :2] - self.model.geom_size[floor, :2] + 0.35
        high = self.data.geom_xpos[floor, :2] + self.model.geom_size[floor, :2] - 0.35
        collisions, inside = [], True
        for fraction in (0.0, 0.5, 1.0):
            scratch = self.drive_scratch
            scratch.qpos[:] = self.data.qpos
            scratch.qpos[qids] += velocity * (duration + 0.1) * fraction
            update_collision_geometry(self.model, scratch)
            collisions.extend(robot_overlaps(self.model, scratch))
            inside = inside and bool(
                np.all(scratch.xpos[self.base, :2] >= low)
                and np.all(scratch.xpos[self.base, :2] <= high)
            )
        self.last_drive = dict(
            accepted=inside and not collisions, inside_floor=inside, collisions=collisions
        )
        return velocity if self.last_drive["accepted"] else np.zeros(3)

    def command(self, *, drive=(0, 0, 0), arm=(0, 0, 0, 0, 0, 0), gripper=-1, steps=50):
        """Arm axes: base forward, left, up, roll, pitch, yaw; grip +1 closes."""
        if (
            len(arm) != 6
            or not all(math.isfinite(v) and abs(v) <= 1 for v in arm)
            or len(drive) != 3
            or not all(math.isfinite(v) and abs(v) <= 0.3 for v in drive)
            or gripper not in (-1, 1)
            or type(steps) is not int
            or not 1 <= steps <= 100
        ):
            raise ValueError("Choose bounded Cartesian arm, base and gripper inputs")
        dt = steps * self.model.opt.timestep
        if self.desired_position is None:
            self.desired_position = self.data.site_xpos[self.site].copy()
            self.desired_orientation = self.data.site_xmat[self.site].reshape(3, 3).copy()
        if any(arm):
            frame = self.data.xmat[self.base].reshape(3, 3)
            position = self.desired_position + frame @ np.asarray(arm[:3]) * (0.06 * dt)
            orientation = (
                rotation_increment(frame @ np.asarray(arm[3:]) * (0.3 * dt))
                @ self.desired_orientation
            )
            lag = np.linalg.norm(position - self.data.site_xpos[self.site])
            plan = solve_cartesian(
                self.model, self.data.qpos.copy(), self.joints, self.site, position, orientation
            )
            plan["tracking_lag_m"] = float(lag)
            target_change = max(
                abs(target - self.arm[index][3])
                for index, target in zip(self.arm_indices, plan["joints_rad"])
            )
            plan["maximum_target_change_rad"] = float(target_change)
            plan["accepted"] = bool(plan["accepted"] and lag <= 0.06 and target_change <= 1.2 * dt)
            self.last_plan = plan
            if plan["accepted"]:
                self.desired_position, self.desired_orientation = position, orientation
                for index, target in zip(self.arm_indices, plan["joints_rad"]):
                    actuator, q, dof, _ = self.arm[index]
                    self.arm[index] = (actuator, q, dof, target)
        if any(drive):
            # Base motion carries the held arm; a subsequent arm command starts
            # in the actual new world frame rather than a stale Cartesian pose.
            self.desired_position = None
            drive = self.plan_drive(np.asarray(drive), dt)
        self.finger_opening = float(np.clip(self.finger_opening - gripper * 0.03 * dt, 0, 0.04))
        for suffix, sign in (("1", 1), ("2", -1)):
            actuator = self.model.actuator("gripper0_right_gripper_finger_joint" + suffix).id
            self.data.ctrl[actuator] = sign * self.finger_opening
        super().step(drive, steps=steps)
        return self.last_plan
