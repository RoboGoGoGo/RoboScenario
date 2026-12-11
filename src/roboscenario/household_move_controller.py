"""Shared contact-feedback pushing for objects that need not fit inside a gripper."""

import numpy as np
from scipy.spatial.transform import Rotation

from .household_ik import pose_cost
from .household_pick_controller import HouseholdPickController


class HouseholdMoveController(HouseholdPickController):
    def __init__(self, native):
        super().__init__(native)
        self.stage = "settle"
        self.hold = self.arm.ref_pos.copy()

    def goto(self, point, rotation, grip):
        origin_rotation = (
            self.arm.goal_ori if self.arm.goal_ori is not None else self.arm.ref_ori_mat
        )
        twist = Rotation.from_matrix(rotation @ origin_rotation.T).as_rotvec()
        origin = self.arm.goal_pos if self.arm.goal_pos is not None else self.arm.ref_pos
        return self.controls.create_action_vector(
            {
                "right": np.r_[
                    np.clip(8 * (point - origin), -1.0, 1.0),
                    np.clip(1.5 * twist, -0.6, 0.6),
                ],
                "right_gripper": [grip],
            }
        )

    def plan_push(self):
        data, model = self.env.sim.data._data, self.env.sim.model._model
        direction = self.env.move_direction
        perpendicular = np.cross([0.0, 0, 1.0], direction)
        low, high = self.env.bounds()
        extent = abs(direction) @ ((high - low) / 2)
        height = low[2] + min((high[2] - low[2]) * 0.5, extent * 0.6, 0.10)
        candidates = []
        for geom in self.env.target_geoms:
            rotation = data.geom_xmat[geom].reshape(3, 3)
            half = abs(rotation) @ model.geom_aabb[geom, 3:]
            center = data.geom_xpos[geom] + rotation @ model.geom_aabb[geom, :3]
            if center[2] - half[2] - 0.005 <= height <= center[2] + half[2] + 0.005:
                local_extent = abs(direction) @ half
                point = center - direction * (local_extent + 0.025)
                point[2] = height
                lateral = abs((point - data.xipos[self.env.target_body]) @ perpendicular)
                candidates.append(
                    (
                        lateral + 0.1 * np.linalg.norm(point[:2] - self.env.robot_stance[:2]),
                        geom,
                        point,
                        half @ abs(perpendicular),
                    )
                )
        if not candidates:
            raise ValueError("No low physical contact surface is available for this push")
        _, self.anchor, point, span = min(candidates, key=lambda value: value[0])
        patches = [point]
        for _, geom, candidate, other_span in candidates:
            separation = abs((candidate - point) @ perpendicular)
            gap = separation - span - other_span
            if (
                geom != self.anchor
                and -0.002 <= gap <= 0.025
                and abs((candidate - point) @ direction) < 0.015
            ):
                patches.append(candidate)
        point = np.mean(patches, axis=0)
        self.contact_lateral = (point - data.xipos[self.env.target_body]) @ perpendicular
        left, right = [data.geom_xpos[list(pads)].mean(0) for pads in self.env.pads]
        across_local = self.arm.ref_ori_mat.T @ (right - left)
        across_local /= np.linalg.norm(across_local)
        local_y = np.cross([0.0, 0, 1.0], across_local)
        local_y /= np.linalg.norm(local_y)
        local = np.column_stack((across_local, local_y, np.cross(across_local, local_y)))
        forward = np.array([0.0, 0, -1.0])
        across = np.cross(direction, [0.0, 0, 1.0])
        offset = self.arm.ref_ori_mat.T @ ((left + right) / 2 - self.arm.ref_pos)
        # A closed hand can push at any wrist yaw. Restricting it to the
        # object's two grasp orientations needlessly drove joints to a limit.
        rotations = []
        for angle in range(0, 360, 45):
            closing = Rotation.from_euler("z", angle, degrees=True).apply(across)
            rotations.append(
                np.column_stack((closing, np.cross(forward, closing), forward)) @ local.T
            )
        self.rotation = min(
            rotations,
            key=lambda rot: (
                np.linalg.norm(Rotation.from_matrix(rot @ self.neutral.T).as_rotvec())
                if self.spec["id"] == "reading-book"
                else pose_cost(self.env, point - rot @ offset, rot)
            ),
        )
        self.contact = point - self.rotation @ offset
        self.outside = self.contact.copy()
        safe_front = ((high + low) / 2) - direction * (extent + 0.10)
        self.outside[:2] = safe_front[:2]
        self.above = self.outside.copy()
        self.flat = high[2] - low[2] < 0.05
        self.above[2] = (
            self.contact[2] + 0.18 if self.flat else max(self.hold[2], self.contact[2] + 0.18)
        )
        self.perpendicular = perpendicular
        self.push_height = self.contact[2]

    def action(self):
        self.age += 1
        if self.stage == "settle":
            if self.age >= 15:
                self.plan_push()
                self.begin("orient" if self.flat else "above")
            return self.goto(self.hold, self.neutral, 1.0)
        if self.stage == "orient":
            twist = Rotation.from_matrix(self.rotation @ self.arm.ref_ori_mat.T).as_rotvec()
            if np.linalg.norm(twist) < 0.10 or self.age >= 100:
                self.lower_first = self.hold.copy()
                self.lower_first[2] = self.above[2]
                self.begin("lower-first")
            return self.goto(self.hold, self.rotation, 1.0)
        if self.stage == "lower-first":
            if np.linalg.norm(self.lower_first - self.arm.ref_pos) < 0.025 or self.age >= 120:
                self.begin("above")
            return self.goto(self.lower_first, self.rotation, 1.0)
        if self.stage == "above":
            if np.linalg.norm(self.above - self.arm.ref_pos) < 0.025 or self.age >= 130:
                self.begin("contact")
            return self.goto(self.above, self.rotation, 1.0)
        if self.stage == "contact":
            if np.linalg.norm(self.outside - self.arm.ref_pos) < 0.02 or self.age >= 100:
                self.begin("insert")
            return self.goto(self.outside, self.rotation, 1.0)
        if self.stage == "insert":
            if np.linalg.norm(self.contact - self.arm.ref_pos) < 0.015 or self.age >= 100:
                self.begin("push")
            return self.goto(self.contact, self.rotation, 1.0)
        if self.stage == "push":
            sample = self.env.evidence()
            if sample["move_progress_m"] >= 0.18 or self.age >= 180:
                self.finish = self.arm.ref_pos.copy()
                self.back = self.finish - self.env.move_direction * 0.12
                self.begin("unload")
                return self.goto(self.finish, self.rotation, -1.0)
            data = self.env.sim.data._data
            # Desired-pose integration can build real actuator force against
            # friction; targets track measured velocity to avoid a shove.
            nominal = 0.03 + self.spec.get("mass", 0.25) * 9.81 * 0.85 / 150
            advance = nominal * np.clip((0.12 - sample["speed_m_s"]) / 0.12, 0.25, 1.0)
            point = self.arm.ref_pos + self.env.move_direction * advance
            sideways = (
                data.xipos[self.env.target_body] - self.arm.ref_pos
            ) @ self.perpendicular + self.contact_lateral
            point += self.perpendicular * np.clip(sideways, -0.012, 0.012)
            point[2] = self.push_height
            return self.goto(point, self.rotation, 1.0)
        if self.stage == "unload" and self.flat:
            # Lift an open hand clear of a thin book before moving back.
            # Retreating at tabletop height can hook a cover and flip it.
            self.back = self.finish.copy()
            self.begin("withdraw")
        if self.stage == "unload":
            # Remove the opposing pad force before retreating. A closed hand
            # can pinch a chair rail and pull the completed push back again.
            if self.age >= 20:
                self.begin("back")
            return self.goto(self.finish, self.rotation, -1.0)
        if self.stage == "back":
            if np.linalg.norm(self.back - self.arm.ref_pos) < 0.025 or self.age >= 100:
                self.begin("withdraw")
            return self.goto(self.back, self.rotation, -1.0)
        return self.goto(self.back + [0, 0, 0.16], self.rotation, -1.0)
