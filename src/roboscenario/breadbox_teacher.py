"""Physically follow a breadbox lid's swing after pinching the raised pull."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_tasks import STATION_BREADBOX_TASK


class BreadboxOpenTeacher:
    supported_tasks = (STATION_BREADBOX_TASK,)

    def __init__(self, adapter, *, pad_servo=False, stable_wrist=False):
        if adapter.spec.config.task not in self.supported_tasks or adapter.spec.config.robots != ("PandaOmron",):
            raise ValueError("The breadbox teacher needs the native PandaOmron controller")
        self.env = adapter.env
        self.robot = self.env.robots[0]
        self.ctrl = self.robot.part_controllers["right"]
        self.composite = self.robot.composite_controller
        self.box = self.env.objects["obj"]
        self.prefix = self.box.naming_prefix
        self.sim = self.env.sim
        self.pad_servo = pad_servo
        self.stable_wrist = stable_wrist
        pads = self.robot.gripper["right"].important_geoms
        self.pad_ids = tuple(tuple(self.sim.model.geom_name2id(name) for name in pads[side])
                             for side in ("left_fingerpad", "right_fingerpad"))
        self.bar = self.sim.model.geom_name2id(self.prefix + "grip_bar")
        self.stage, self.age, self.attempt = "approach", 0, 0
        self.counts = {"pinch_ticks": 0, "max_lid_rad": 0., "attempts": 1}

    def start(self, stage):
        self.stage, self.age = stage, 0

    def reference_goal(self, target, orientation):
        if not self.pad_servo:
            return target
        center = np.mean([self.sim.data.geom_xpos[list(ids)].mean(0) for ids in self.pad_ids], axis=0)
        offset = self.ctrl.ref_ori_mat.T @ (center-self.ctrl.ref_pos)
        return target-orientation @ offset

    def move(self, goal, rotation, grip):
        shift = self.ctrl.origin_ori.T @ (goal - self.ctrl.ref_pos)
        error = Rotation.from_matrix(rotation @ self.ctrl.ref_ori_mat.T).as_rotvec()
        error = self.ctrl.origin_ori.T @ error
        delta = np.r_[np.clip(shift*11, -.55, .55), np.clip(error*1.7, -.58, .58)]
        return self.composite.create_action_vector({"right": delta, "right_gripper": [grip], "base_mode": -1.})

    def action(self):
        self.age += 1
        data = self.sim.data
        handle = data.get_site_xpos(self.prefix + "grip_center").copy()
        lid_body = self.prefix + "lid"
        hinge = data.get_body_xpos(lid_body).copy()
        lid_angle = float(data.get_joint_qpos(self.prefix + "lid_hinge"))
        lid_frame = data.get_body_xmat(lid_body).copy()
        self.counts["max_lid_rad"] = max(self.counts["max_lid_rad"], lid_angle)
        touching = {int(x.geom2 if x.geom1 == self.bar else x.geom1) for x in data.contact[:data.ncon]
                    if self.bar in (x.geom1, x.geom2)}
        if all(touching.intersection(ids) for ids in self.pad_ids):
            self.counts["pinch_ticks"] += 1
        # Align to the lid, alternating the jaw interval across and along the bar.
        first = lid_frame[:, 0 if self.attempt % 2 == 0 else 1]
        down = -lid_frame[:, 2]
        if self.stage == "approach":
            self.sign = 1 if first @ self.ctrl.ref_ori_mat[:, 0] >= 0 else -1
        first = first * self.sign
        rotation = np.column_stack((first, np.cross(down, first), down))
        target = handle - .004*down
        if self.stage == "approach":
            goal = self.reference_goal(target - .115*down, rotation)
            if np.linalg.norm(goal-self.ctrl.ref_pos) < .038 or self.age >= 95:
                self.start("descend")
            return self.move(goal, rotation, -1.)
        if self.stage == "descend":
            goal = self.reference_goal(target, rotation)
            if np.linalg.norm(goal-self.ctrl.ref_pos) < .016 or self.age >= 75:
                self.start("pinch")
            return self.move(goal, rotation, -1.)
        if self.stage == "pinch":
            if self.age >= 24:
                self.start("swing")
                self.swing_high, self.last_progress = lid_angle, 0
                self.start_swing_angle = lid_angle
                self.pinch_orientation = rotation.copy()
            return self.move(self.reference_goal(target, rotation), rotation, 1.)
        if self.stage == "swing":
            if lid_angle >= 1.59:
                self.retreat = self.ctrl.ref_pos + [0., 0., .23]
                self.retreat_rotation = rotation
                self.start("release")
                return self.move(self.ctrl.ref_pos, rotation, -1.)
            if lid_angle > self.swing_high+.035:
                self.swing_high, self.last_progress = lid_angle, self.age
            stalled = self.age-self.last_progress >= 54
            if self.age >= 120 and (not (self.pad_servo or self.stable_wrist) or stalled or self.age >= 195):
                self.attempt += 1
                self.counts["attempts"] += 1
                self.start("approach")
                return self.move(self.reference_goal(target-.13*down, rotation), rotation, -1.)
            lead = min(.20, .06+.0018*self.age, 1.68-lid_angle)
            swing = Rotation.from_rotvec(-lid_frame[:, 0]*lead).as_matrix()
            goal = hinge + swing @ (target-hinge)
            aim = swing @ rotation
            if self.stable_wrist:
                # The pull is parallel to the hinge. Keep most of the original
                # finger pose instead of asking the wrist to rotate through the full arc.
                total = lid_angle+lead-self.start_swing_angle
                aim = Rotation.from_rotvec(-lid_frame[:,0]*(.32*total)).as_matrix() @ self.pinch_orientation
            return self.move(self.reference_goal(goal,aim),aim,1.)
        return self.move(self.retreat, self.retreat_rotation, -1.)
