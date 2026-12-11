"""Physically grasp a native drawer handle before pulling the joint open."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_tasks import STATION_OPEN_TASK


class DrawerOpenTeacher:
    supported_tasks = ("OpenDrawer",STATION_OPEN_TASK)

    def __init__(self, adapter):
        self.adapter = adapter
        native = adapter.env
        if adapter.spec.config.task not in self.supported_tasks or adapter.spec.config.robots != ("PandaOmron",):
            raise ValueError("Drawer opening uses the native PandaOmron OpenDrawer contract")
        self.drawer = native.drawer
        self.robot = native.robots[0]
        self.arm = self.robot.part_controllers["right"]
        self.controls = self.robot.composite_controller
        sim = native.sim
        frame = sim.data.get_body_xmat(self.drawer.root_body)
        self.front, self.side = -frame[:, 1].copy(), frame[:, 0].copy()
        if self.side @ self.arm.ref_ori_mat[:, 0] < 0:
            self.side *= -1
        self.base_rotation = np.column_stack((self.side, np.cross(-self.front, self.side), -self.front))
        self.handle_id = sim.model.geom_name2id(f"{self.drawer.name}_door_handle_reg_main")
        self.stage, self.age, self.retry = "approach", 0, 0
        self.grip_point = None
        self.open_start = 0.0
        self.counts = {"grasp_attempts": 0}
        prefix = self.drawer.name+"_original_pull_"
        self.original_pull_ids = {i for i,name in enumerate(sim.model.geom_names)
                                  if name and name.startswith(prefix) and not name.endswith("_visual")}
        self.gripper_ids = {sim.model.geom_name2id(name) for name in self.robot.gripper["right"].contact_geoms}
        if self.original_pull_ids:
            self.counts["original_pull_contact_ticks"] = 0

    def grasp_parameters(self):
        return ((0.0, 0.0, 0.009, 0.0), (np.pi / 2, 0.004, 0.012, 0.0),
                (-np.pi / 2, -0.006, 0.009, 0.0))[self.retry % 3]

    def action(self):
        self.age += 1
        native = self.adapter.env
        handle = native.sim.data.geom_xpos[self.handle_id].copy()
        stroke = next(iter(self.drawer.get_door_state(native).values()))
        if self.original_pull_ids:
            contacts = native.sim.data.contact[:native.sim.data.ncon]
            if any(((c.geom1 in self.original_pull_ids and c.geom2 in self.gripper_ids)
                    or (c.geom2 in self.original_pull_ids and c.geom1 in self.gripper_ids)) for c in contacts):
                self.counts["original_pull_contact_ticks"] += 1
            self.counts["maximum_observed_open_fraction"] = max(stroke,self.counts.get("maximum_observed_open_fraction",0.))
        roll, height, outward, tilt = self.grasp_parameters()
        desired = (Rotation.from_rotvec(self.side * tilt).as_matrix()
                   @ Rotation.from_rotvec(-self.front * roll).as_matrix() @ self.base_rotation)
        dori = Rotation.from_matrix(desired @ self.arm.ref_ori_mat.T).as_rotvec()
        contact = handle + [0.0, 0.0, height] + self.front * outward
        pregrasp = contact + self.front * 0.16
        if self.stage == "approach" and (
            (np.linalg.norm(pregrasp - self.arm.ref_pos) < 0.035 and np.linalg.norm(dori) < 0.6)
            or self.age > 91
        ):
            self.stage, self.age = "insert", 0
        elif self.stage == "insert" and (
            (self.age > 28 and np.linalg.norm(contact - self.arm.ref_pos) < 0.022) or self.age > 56
        ):
            self.stage, self.age = "grasp", 0
            self.counts["grasp_attempts"] += 1
        elif self.stage == "grasp" and self.age > 19:
            self.stage, self.age = "pull", 0
            self.grip_point = contact.copy()
            self.open_start = stroke
        elif self.stage == "pull" and (
            (self.age > 48 and stroke - self.open_start < 0.09) or self.age > 140
        ):
            self.stage, self.age = "withdraw", 0
        elif self.stage == "withdraw" and self.age > 22:
            self.stage, self.age = "approach", 0
            self.retry += 1
        grip = -1.0
        if self.stage == "approach":
            goal = pregrasp
        elif self.stage == "insert":
            goal = contact + self.front * max(0.0, 0.16 - 0.005 * self.age)
        elif self.stage == "grasp":
            goal, grip = contact, 1.0
        elif self.stage == "pull":
            goal = self.grip_point + self.front * min(0.37, self.age * 0.0034)
            grip = 1.0
        else:
            goal = contact + self.front * 0.23
        shift = self.arm.origin_ori.T @ (goal - self.arm.ref_pos)
        rotation = self.arm.origin_ori.T @ dori
        arm = np.r_[np.clip(shift * 11.0, -0.65, 0.65), np.clip(rotation * 1.7, -0.65, 0.65)]
        return self.controls.create_action_vector({"right": arm, "right_gripper": [grip]})


class DrawerOpenRecoveryTeacher(DrawerOpenTeacher):
    """Search below the handle plane before trying large wrist rotations."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.base = self.robot.part_controllers["base"]
        self.pending_base = None
        self.base_age = 0

    def grasp_parameters(self):
        options = [(0.0, 0.0, 0.009, 0.0), (0.0, -0.028, -0.012, 0.19),
                   (0.0, -0.063, -0.012, 0.25), (np.pi / 2, -0.034, -0.008, 0.11),
                   (-np.pi / 2, -0.034, -0.012, 0.11)]
        return options[self.retry % len(options)]

    def action(self):
        if self.pending_base is not None:
            position, frame = self.base.get_base_pose()
            delta = self.pending_base - position[:2]
            self.base_age += 1
            if np.linalg.norm(delta) >= 0.02 and self.base_age <= 34:
                local = frame.T @ np.r_[delta, 0.0]
                return self.controls.create_action_vector({"base": [*np.clip(local[:2] * 2.6, -0.23, 0.23), 0.0],
                                                           "base_mode": 1, "right_gripper": [-1.0]})
            self.pending_base = None
        previous = self.retry
        action = super().action()
        if self.retry > previous and self.retry == 1:
            handle = self.adapter.env.sim.data.geom_xpos[self.handle_id]
            base, _ = self.base.get_base_pose()
            shift = np.clip((handle - base) @ self.side, -0.15, 0.15)
            self.pending_base = base[:2] + self.side[:2] * shift + self.front[:2] * 0.04
            self.base_age = 0
        return action
