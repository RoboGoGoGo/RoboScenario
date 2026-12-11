"""State-feedback baseline using native arm and gripper controls exclusively."""

import numpy as np
from scipy.spatial.transform import Rotation

from .domestic_model import ROOMS
from .household_robot import PLACEMENT_MARGIN_M


class HouseholdPickController:
    def __init__(self, native):
        self.env = native
        self.robot = native.robots[0]
        self.arm = self.robot.part_controllers["right"]
        self.controls = self.robot.composite_controller
        self.spec = next(
            s for s in ROOMS[native.room_kind]["props"] if s["id"] == native.asset_name
        )
        self.short_approach = native.goal_kind in ("basket", "toy-chest") and self.spec["kind"] in (
            "toy-car",
            "toy-train",
        )
        self.stage = "raise"
        self.age = 0
        self.high = self.arm.ref_pos.copy()
        self.high[2] = max(self.high[2], self.spec["pos"][2] + 0.35)
        self.neutral = self.arm.ref_ori_mat.copy()
        self.grasp = None
        self.attempt = 0
        self.lost_ticks = 0
        if self.spec["kind"] == "lamp":
            self.high[2] = max(self.high[2], self.spec["pos"][2] + 0.60)
            source = self.env.sim.data._data.xpos[self.env.target_body]
            away = self.arm.ref_pos - source
            away[2] = 0
            away /= np.linalg.norm(away)
            self.retract = self.arm.ref_pos + away * 0.18
            self.high[:2] = self.retract[:2]
            self.stage = "retract"

    def goto(self, point, rotation, grip):
        error = point - self.arm.ref_pos
        twist = Rotation.from_matrix(rotation @ self.arm.ref_ori_mat.T).as_rotvec()
        limits = np.full(3, 0.55)
        if grip > 0:
            # Leave enough native vertical actuator command to support the
            # declared payload; the old cap could not lift a 550 g lamp.
            limits[2] = np.clip(self.spec.get("mass", 0.25) * 9.81 / (150 * 0.05) + 0.20, 0.55, 1.0)
        return self.controls.create_action_vector(
            {
                "right": np.r_[
                    np.clip(8 * error, -limits, limits), np.clip(1.5 * twist, -0.6, 0.6)
                ],
                "right_gripper": [grip],
            }
        )

    def plan(self):
        data = self.env.sim.data._data
        left, right = [data.geom_xpos[list(pads)].mean(0) for pads in self.env.pads]
        local_axis = self.arm.ref_ori_mat.T @ (right - left)
        local_axis /= np.linalg.norm(local_axis)
        local_z = np.array([0.0, 0, 1.0])
        local_y = np.cross(local_z, local_axis)
        local_y /= np.linalg.norm(local_y)
        local_z = np.cross(local_axis, local_y)
        local = np.column_stack((local_axis, local_y, local_z))
        body = data.xpos[self.env.target_body].copy()
        body_rotation = data.xmat[self.env.target_body].reshape(3, 3)
        forward = np.array([0.0, 0, -1.0])
        across = np.array([1.0, 0, 0])
        point = data.xipos[self.env.target_body].copy()
        kind = self.spec["kind"]
        if kind == "toy-robot":
            forward = np.array([1.0, 0, 0])
            across = np.array([0.0, 1.0, 0])
            point = body + [0, 0, 0.115]
        elif kind in ("toy-car", "toy-train"):
            point = body + body_rotation @ [-0.018, 0, 0.18]
            across = body_rotation @ [-1.0, 0, 0]
        elif kind == "teddy":
            point = body + body_rotation @ [-0.097, 0, 0.16]
            across = body_rotation @ [0.0, 1.0, 0]
            forward = body_rotation @ (np.array([1.0, 0, -1.0]) / np.sqrt(2))
        elif kind == "basket":
            approach = body_rotation.T @ (self.env.robot_stance - body)
            normal = np.array([1.0 if approach[0] >= 0 else -1.0, 0, 0])
            local_point = normal * (self.spec["half"][0] + 0.025)
            local_point[2] = 2 * self.spec["half"][2] + 0.060
            point = body + body_rotation @ local_point
            forward = -body_rotation @ normal
            across = body_rotation @ [0.0, 0, 1.0]
        elif kind == "ball":
            point = body + body_rotation @ [0, 0, 0.225]
            across = body_rotation @ [0.0, 1.0, 0]
        elif kind == "block":
            point = body + body_rotation @ [0, 0, 2 * self.spec["half"][2] + 0.038]
            # The round knob permits any closing yaw; keep the wrist near
            # its measured orientation rather than commanding an arbitrary X.
            across = right - left
            across[2] = 0
            across /= np.linalg.norm(across)
        elif kind == "clock":
            point = body + body_rotation @ [0, 0, 0.05]
            across = body_rotation @ [0.0, 1.0, 0]
        elif kind == "lamp":
            point = body + body_rotation @ [0, 0, 0.235]
            forward = body - self.env.robot_stance
            forward[2] = 0
            forward /= np.linalg.norm(forward)
            across = np.cross([0.0, 0, 1.0], forward)
            forward = (forward + [0, 0, -1.0]) / np.sqrt(2)
        elif kind == "mug":
            point = body + body_rotation @ [0.069, 0, 0.06]
            forward = body_rotation @ [-1.0, 0, 0]
            across = body_rotation @ [0.0, 1.0, 0]
        elif kind in ("phone", "remote"):
            point = body + [0, 0, 0.012]
        offset = self.arm.ref_ori_mat.T @ ((left + right) / 2 - self.arm.ref_pos)
        candidates = [
            np.column_stack((sign * across, np.cross(forward, sign * across), forward)) @ local.T
            for sign in (1.0, -1.0)
        ]
        if kind == "lamp":
            horizontal = forward.copy()
            horizontal[2] = 0
            horizontal /= np.linalg.norm(horizontal)
            candidates = []
            for angle in (-60, -30, 0, 30, 60):
                direction = Rotation.from_euler("z", angle, degrees=True).apply(horizontal)
                closing = np.cross([0.0, 0, 1.0], direction)
                for slope in (0.0, 0.5):
                    approach = direction + [0, 0, -slope]
                    approach /= np.linalg.norm(approach)
                    candidates.extend(
                        np.column_stack(
                            (sign * closing, np.cross(approach, sign * closing), approach)
                        )
                        @ local.T
                        for sign in (1.0, -1.0)
                    )
        if kind in ("phone", "remote"):
            desired = candidates[0]
        else:
            from .household_ik import pose_cost

            preferred_rotation = (
                candidates[0]
                if kind != "lamp"
                else np.column_stack((across, np.cross(forward, across), forward)) @ local.T
            )

            def score(rotation):
                grasp = point - rotation @ offset
                approach = rotation @ local[:, 2]
                preference = (
                    0.5
                    * np.linalg.norm(
                        Rotation.from_matrix(rotation @ preferred_rotation.T).as_rotvec()
                    )
                    if kind == "lamp"
                    else 0.0
                )
                return (
                    preference
                    + pose_cost(self.env, grasp, rotation)
                    + pose_cost(self.env, grasp - approach * 0.16, rotation)
                )

            desired = min(candidates, key=score)
        self.rotation = desired
        forward = desired @ local[:, 2]
        self.grasp = point - desired @ offset
        self.pregrasp = self.grasp - forward * (
            0.08 if kind == "basket" or self.short_approach else 0.16
        )
        self.lift = self.grasp + [
            0,
            0,
            0.45 if kind == "basket" else 0.25 if kind == "teddy" else 0.18,
        ]
        self.pick_start = data.xipos[self.env.target_body].copy()

    def begin(self, stage):
        self.stage = stage
        self.age = 0

    def action(self):
        self.age += 1
        sample = self.env.evidence()
        if (
            self.stage == "lift"
            and self.age > 55
            and not sample["grasped"]
            and sample["speed_m_s"] < 0.08
            and self.attempt < 2
        ):
            self.attempt += 1
            self.recovery_point = self.arm.ref_pos + [0, 0, 0.20]
            self.begin("recover")
        if (
            self.env.goal_kind != "lift"
            and self.env.ever_lifted
            and self.stage in ("carry", "lower", "retreat")
        ):
            self.lost_ticks = self.lost_ticks + 1 if not sample["grasped"] else 0
            if (
                self.lost_ticks > 30
                and sample["speed_m_s"] < 0.08
                and self.env.place_ticks == 0
                and self.attempt < 2
            ):
                self.attempt += 1
                self.lost_ticks = 0
                self.recovery_point = self.arm.ref_pos + [0, 0, 0.20]
                self.begin("recover")
        if self.stage == "recover":
            if np.linalg.norm(self.recovery_point - self.arm.ref_pos) < 0.035 or self.age > 100:
                self.plan()
                self.orient_point = self.pregrasp.copy()
                self.orient_point[2] = max(self.recovery_point[2], self.pregrasp[2] + 0.12)
                if self.short_approach:
                    self.orient_point = self.arm.ref_pos.copy()
                self.begin("orient")
            return self.goto(self.recovery_point, self.rotation, -1.0)
        if self.stage == "retract":
            if np.linalg.norm(self.retract - self.arm.ref_pos) < 0.025 or self.age > 80:
                self.begin("raise")
            return self.goto(self.retract, self.neutral, -1.0)
        if self.stage in ("raise-carry", "carry", "lower"):
            data = self.env.sim.data._data
            # The object can rotate or slip slightly in a physical grasp.
            # Recompute the measured offset instead of assuming a rigid weld.
            self.pick_offset = self.arm.ref_pos - data.xipos[self.env.target_body]
            self.goal[:2] = data.geom_xpos[self.env.floor_id, :2]
        if self.stage == "raise":
            if (
                np.linalg.norm(self.high - self.arm.ref_pos) < 0.035 and self.age >= 15
            ) or self.age >= 100:
                self.plan()
                self.orient_point = self.pregrasp.copy()
                self.orient_point[2] = max(self.high[2], self.pregrasp[2] + 0.18)
                if self.spec["kind"] == "clock" or self.short_approach:
                    # Rotate before translating; stretching to a high pose
                    # over a distant object can straighten the elbow at its limit.
                    self.orient_point = self.arm.ref_pos.copy()
                self.begin("orient")
            return self.goto(self.high, self.neutral, -1.0)
        if self.stage == "orient":
            if (
                np.linalg.norm(self.orient_point - self.arm.ref_pos) < 0.025
                and np.linalg.norm(
                    Rotation.from_matrix(self.rotation @ self.arm.ref_ori_mat.T).as_rotvec()
                )
                < 0.15
                or self.age >= 100
            ):
                self.begin("approach")
            return self.goto(self.orient_point, self.rotation, -1.0)
        if self.stage == "approach":
            if (
                np.linalg.norm(self.pregrasp - self.arm.ref_pos) < 0.025
                and np.linalg.norm(
                    Rotation.from_matrix(self.rotation @ self.arm.ref_ori_mat.T).as_rotvec()
                )
                < 0.15
                or self.age >= 140
            ):
                self.begin("insert")
            return self.goto(self.pregrasp, self.rotation, -1.0)
        if self.stage == "insert":
            if np.linalg.norm(self.grasp - self.arm.ref_pos) < 0.015 or self.age >= 90:
                self.begin("close")
            return self.goto(self.grasp, self.rotation, -1.0)
        if self.stage == "close":
            if self.age >= 25:
                self.begin("lift")
            return self.goto(self.grasp, self.rotation, 1.0)
        if (
            self.stage == "lift"
            and self.env.goal_kind != "lift"
            and sample["grasped"]
            and sample["position"][2] - self.pick_start[2] > 0.065
        ):
            data = self.env.sim.data._data
            self.pick_offset = self.arm.ref_pos - data.xipos[self.env.target_body]
            self.goal = data.geom_xpos[self.env.floor_id].copy()
            low, high = self.env.bounds()
            height = data.xipos[self.env.target_body, 2] - low[2]
            self.goal[2] += (
                self.env.sim.model._model.geom_size[self.env.floor_id, 2] + height + 0.008
            )
            self.carry_height = max(0.48, self.spec["pos"][2] + 0.35)
            self.raise_target = self.arm.ref_pos.copy()
            self.raise_target[2] = self.carry_height + self.pick_offset[2]
            self.begin("raise-carry")
        if self.stage == "raise-carry":
            if np.linalg.norm(self.raise_target - self.arm.ref_pos) < 0.025 or self.age >= 100:
                self.begin("carry")
            return self.goto(self.raise_target, self.rotation, 1.0)
        if self.stage == "carry":
            point = self.place_target(above=True)
            low, high = self.env.bounds(frame=self.env.floor_id)
            half = self.env.sim.model._model.geom_size[self.env.floor_id]
            safely_over_opening = np.all(low[:2] > -half[:2] + PLACEMENT_MARGIN_M) and np.all(
                high[:2] < half[:2] - PLACEMENT_MARGIN_M
            )
            if safely_over_opening and self.age > 20:
                self.begin("lower")
            return self.goto(point, self.rotation, 1.0)
        if self.stage == "lower":
            point = self.place_target(above=False)
            sample = self.env.evidence()
            if (
                sample["inside"]
                and sample["supported"]
                or np.linalg.norm(point - self.arm.ref_pos) < 0.012
            ):
                self.release = self.arm.ref_pos.copy()
                self.begin("release")
            return self.goto(point, self.rotation, 1.0)
        if self.stage == "release":
            if self.age >= 25:
                self.begin("retreat")
            return self.goto(self.release, self.rotation, -1.0)
        if self.stage == "retreat":
            return self.goto(self.release + [0, 0, 0.16], self.rotation, -1.0)
        return self.goto(self.lift, self.rotation, 1.0)

    def place_target(self, *, above):
        data, model = self.env.sim.data._data, self.env.sim.model._model
        low, high = self.env.bounds(frame=self.env.floor_id)
        # Center the entire physical footprint in the moving receiver frame.
        # COM-only targeting can leave a wheel or bumper over the rim.
        correction = -(low + high) / 2
        correction[2] = (
            (self.carry_height - data.xipos[self.env.target_body, 2])
            if above
            else model.geom_size[self.env.floor_id, 2] + 0.003 - low[2]
        )
        rotation = data.geom_xmat[self.env.floor_id].reshape(3, 3)
        if above:
            delta = rotation @ np.r_[correction[:2], 0.0]
            delta[2] = correction[2]
        else:
            delta = rotation @ correction
        return self.arm.ref_pos + delta
