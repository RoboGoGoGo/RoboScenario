"""Generate drawer-closing demonstrations through physical robot contact."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_tasks import (
    STATION_CLOSE_TASK,
    STATION_DRAWER_MICROWAVE_TASK,
    STATION_PANTRY_CLOSE_TASK,
    STATION_TRANSFER_CLOSE_TASK,
)


class DrawerCloseTeacher:
    """Track the moving handle and push along the drawer's slide axis."""

    def __init__(self, adapter):
        self.adapter = adapter
        native = adapter.env
        if adapter.spec.config.task not in ("CloseDrawer", STATION_CLOSE_TASK,
                                            "RoboScenarioFetchToolAndShutDrawer", STATION_TRANSFER_CLOSE_TASK,
                                            STATION_DRAWER_MICROWAVE_TASK,
                                            STATION_PANTRY_CLOSE_TASK,
                                            ) or adapter.spec.config.robots != (
            "PandaOmron",
        ):
            raise ValueError("Drawer closing requires the native PandaOmron CloseDrawer task")
        self.drawer = native.drawer
        sim = native.sim
        frame = sim.data.get_body_xmat(self.drawer.root_body)
        self.front = -frame[:, 1].copy()
        self.lateral = frame[:, 0].copy()
        target_name = f"{self.drawer.name}_door_handle_reg_main"
        if target_name not in sim.model.geom_names:
            raise ValueError(f"No native drawer handle region {target_name}")
        self.target_id = sim.model.geom_name2id(target_name)
        robot = native.robots[0]
        self.controller = robot.part_controllers["right"]
        self.parts = robot.composite_controller._action_split_indexes
        if self.controller.input_ref_frame != "base" or self.parts["right"] != (0, 6):
            raise ValueError("Unexpected drawer teacher controller contract")
        if self.lateral @ self.controller.ref_ori_mat[:, 0] < 0:
            self.lateral *= -1
        self.rotation = np.column_stack(
            (self.lateral, np.cross(-self.front, self.lateral), -self.front)
        )
        self.stage = "approach"
        self.stage_age = 0
        self.attempt = 0

    def action(self):
        handle = self.adapter.env.sim.data.geom_xpos[self.target_id].copy()
        ctrl = self.controller
        roll, height = ((0.0, 0.0), (np.pi / 2, 0.012), (-np.pi / 2, -0.01))[
            self.attempt % 3
        ]
        desired = Rotation.from_rotvec(-self.front * roll).as_matrix() @ self.rotation
        dori = Rotation.from_matrix(desired @ ctrl.ref_ori_mat.T).as_rotvec()
        handle[2] += height
        approach = handle + self.front * 0.17
        if self.stage == "approach" and (
            (np.linalg.norm(approach - ctrl.ref_pos) < 0.045 and np.linalg.norm(dori) < 0.6)
            or self.stage_age >= 70
        ):
            self.stage, self.stage_age = "push", 0
        elif self.stage == "push" and self.stage_age >= 100:
            self.stage, self.stage_age = "approach", 0
            self.attempt += 1
        distance = max(-0.035, 0.17 - self.stage_age * 0.004) if self.stage == "push" else 0.17
        goal = handle + self.front * distance
        result = np.zeros(len(self.adapter.spec.action_names))
        result[:3] = np.clip(ctrl.origin_ori.T @ (goal - ctrl.ref_pos) * 11.0, -0.65, 0.65)
        result[3:6] = np.clip(ctrl.origin_ori.T @ dori * 1.7, -0.65, 0.65)
        result[slice(*self.parts["right_gripper"])] = 1.0
        result[-1] = -1.0
        self.stage_age += 1
        return result


class DrawerCloseRecoveryTeacher(DrawerCloseTeacher):
    """Keep pushing while the drawer moves. Reposition for failed low reaches."""

    def __init__(self, adapter):
        super().__init__(adapter)
        robot = adapter.env.robots[0]
        self.base = robot.part_controllers["base"]
        self.state = "first"
        self.age = 0
        self.last_progress = 0
        self.lowest_fraction = 1.0
        self.retry = 0
        self.base_goal = None

    def _arm_at(self, goal, direction):
        axis = direction / np.linalg.norm(direction)
        matrix = np.column_stack((self.lateral, np.cross(axis, self.lateral), axis))
        ctrl = self.controller
        dori = Rotation.from_matrix(matrix @ ctrl.ref_ori_mat.T).as_rotvec()
        action = np.zeros(len(self.adapter.spec.action_names))
        action[:3] = np.clip(ctrl.origin_ori.T @ (goal - ctrl.ref_pos) * 11.0, -0.65, 0.65)
        action[3:6] = np.clip(ctrl.origin_ori.T @ dori * 1.7, -0.65, 0.65)
        action[slice(*self.parts["right_gripper"])] = 1.0
        action[-1] = -1.0
        return action

    def action(self):
        self.age += 1
        native = self.adapter.env
        handle = native.sim.data.geom_xpos[self.target_id].copy()
        fraction = min(self.drawer.get_door_state(native).values())
        if fraction < self.lowest_fraction - 0.025:
            self.last_progress = self.age
            self.lowest_fraction = fraction

        if self.state == "first":
            if self.stage != "push" or self.stage_age < 85 or self.age - self.last_progress < 23:
                self.stage_age = min(self.stage_age, 99) if self.stage == "push" else self.stage_age
                return super().action()
            self.state = "withdraw"
            self.age = 1

        if self.state == "withdraw":
            target = handle + self.front * 0.24
            if self.age >= 23:
                position, _ = self.base.get_base_pose()
                pos = np.asarray(position)
                # Reduce sideways reach without advancing the whole base into the drawer.
                side = np.clip((handle - pos) @ self.lateral, -0.19, 0.19)
                retreat = 0.06 if self.retry else 0.0
                self.base_goal = pos[:2] + self.lateral[:2] * side + self.front[:2] * retreat
                self.state, self.age = "base", 0
                self.retry += 1
            return self._arm_at(target, -self.front)

        if self.state == "base":
            position, orientation = self.base.get_base_pose()
            delta = self.base_goal - np.asarray(position)[:2]
            if np.linalg.norm(delta) > 0.02 and self.age < 42:
                error = np.asarray(orientation).T @ np.r_[delta, 0.0]
                action = np.zeros(len(self.adapter.spec.action_names))
                action[slice(*self.parts["base"])] = [*np.clip(error[:2] * 2.2, -0.20, 0.20), 0.0]
                action[slice(*self.parts["right_gripper"])] = 1.0
                action[-1] = 1.0
                return action
            self.state, self.age, self.last_progress = "retry", 0, 0

        direction = -self.front - [0.0, 0.0, 0.32 if self.retry % 2 else -0.22]
        height = -0.028 if self.retry % 2 else -0.044
        if self.age >= 125 and self.age - self.last_progress > 35:
            self.state, self.age = "withdraw", 0
        distance = max(-0.075, 0.21 - max(self.age - 23, 0) * 0.004)
        return self._arm_at(handle + self.front * distance + [0.0, 0.0, height], direction)
