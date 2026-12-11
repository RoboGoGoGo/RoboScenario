"""Extract an actual grasped utensil, place it on the counter, and close the drawer."""

import numpy as np
from scipy.spatial.transform import Rotation

from .drawer_teacher import DrawerCloseRecoveryTeacher
from .kitchen_tasks import closed


class DrawerFetchTeacher:
    def __init__(self, adapter):
        if (adapter.spec.config.task != "RoboScenarioFetchToolAndShutDrawer"
                or adapter.spec.config.robots != ("PandaOmron",)):
            raise ValueError("This teacher requires the authored PandaOmron drawer-fetch program")
        self.adapter = adapter
        self.env = adapter.env
        self.robot = self.env.robots[0]
        self.arm = self.robot.part_controllers["right"]
        self.controls = self.robot.composite_controller
        self.object = self.env.objects["obj"]
        self.stage, self.age, self.attempt = "plan", 0, 0
        self.close_teacher = None
        self.counts = {"grasp_attempts": 0, "transport_attempts": 0, "placed_attempts": 0}

    def goto(self, destination, grip):
        error = self.arm.origin_ori.T @ (destination - self.arm.ref_pos)
        rot = self.arm.origin_ori.T @ Rotation.from_matrix(self.rotation @ self.arm.ref_ori_mat.T).as_rotvec()
        command = np.r_[np.clip(error * 10.0, -0.63, 0.63), np.clip(rot * 1.5, -0.61, 0.61)]
        return self.controls.create_action_vector({"right": command, "right_gripper": [grip]})

    def near(self, goal, *, radius=0.028, timeout=95):
        return np.linalg.norm(self.arm.ref_pos - goal) < radius or self.age >= timeout

    def begin(self, stage):
        self.stage, self.age = stage, 0

    def tool_geometry(self):
        sim = self.env.sim
        index = self.env.obj_body_id["obj"]
        pos = sim.data.body_xpos[index].copy()
        quat = sim.data.body_xquat[index][[1, 2, 3, 0]]
        corners = np.asarray(self.object.get_bbox_points(trans=pos, rot=quat))
        return pos, corners

    def grasp_pose(self, pos, corners):
        center = corners.mean(0)
        vectors = (corners - center)[:, :2]
        _, directions = np.linalg.eigh(vectors.T @ vectors)
        approach = np.r_[directions[:, -1], 0.0]
        if approach @ self.arm.ref_ori_mat[:, 0] < 0:
            approach *= -1
        down = np.array([0.0, 0.0, -1.0])
        rotation = np.column_stack((approach, np.cross(down, approach), down))
        roll = (0.0, np.pi / 2, 0.0)[self.attempt % 3]
        self.rotation = Rotation.from_rotvec(down * roll).as_matrix() @ rotation
        local_shift = (0, 0, 0.035)[self.attempt % 3]
        z = max((corners[:, 2].min() + corners[:, 2].max()) / 2, corners[:, 2].min() + 0.009)
        self.target = np.r_[center[:2], z] + approach * local_shift
        self.pregrasp = self.target + [0.0, 0.0, 0.14]
        self.source_z = float(pos[2])

    def destination(self, pos, corners):
        from robocasa.utils.object_utils import point_in_fixture

        counter = self.env.counter
        p0, px, py, pz = counter.get_ext_sites(relative=False)
        direction = px - p0
        direction /= np.linalg.norm(direction)
        # Preserve a gap from the native obstacle rather than placing onto it.
        distractor = self.env.sim.data.body_xpos[self.env.obj_body_id["distr"]].copy()
        candidates = [distractor + direction * distance for distance in (0.17, -0.17, 0.25, -0.25)]
        eligible = [value for value in candidates if point_in_fixture(value, counter, only_2d=True)]
        dest = min(eligible, key=lambda value: np.linalg.norm(value[:2] - pos[:2])) if eligible else (
            p0 + (px - p0 + py - p0) * 0.5
        )
        dest[2] = pz[2] + pos[2] - corners[:, 2].min() + 0.029
        return dest + (self.arm.ref_pos - pos)

    def lift_waypoint(self):
        return self.target + [0.0, 0.0, 0.27]

    def action(self):
        from robocasa.utils.object_utils import check_obj_any_counter_contact

        self.age += 1
        pos, corners = self.tool_geometry()
        grasped = self.env._check_grasp(self.robot.gripper["right"], self.object)
        if self.stage == "plan":
            self.grasp_pose(pos, corners)
            self.begin("approach")
        if self.stage == "approach":
            if self.near(self.pregrasp, radius=0.044):
                self.begin("lower")
            return self.goto(self.pregrasp, -1.0)
        if self.stage == "lower":
            if self.near(self.target, radius=0.017, timeout=64):
                self.begin("grasp")
                self.counts["grasp_attempts"] += 1
            return self.goto(self.target, -1.0)
        if self.stage == "grasp":
            if self.age >= 20:
                self.lift = self.lift_waypoint()
                self.begin("lift")
            return self.goto(self.target, 1.0)
        if self.stage == "lift":
            if self.age >= 31 and not grasped and pos[2] < self.source_z + 0.035:
                self.attempt += 1
                self.begin("plan")
            elif self.near(self.lift, radius=0.042, timeout=75):
                self.drop = self.destination(pos, corners)
                self.carry = np.r_[self.drop[:2], max(self.lift[2], self.drop[2] + 0.12)]
                self.begin("transport")
                self.counts["transport_attempts"] += 1
            return self.goto(self.lift, 1.0)
        if self.stage == "transport":
            if self.near(self.carry, radius=0.043, timeout=94):
                self.begin("drop-height")
            return self.goto(self.carry, 1.0)
        if self.stage == "drop-height":
            if self.near(self.drop, radius=0.024, timeout=68):
                self.begin("release")
                self.counts["placed_attempts"] += 1
            return self.goto(self.drop, 1.0)
        if self.stage == "release":
            if self.age >= 20:
                self.retreat = self.drop + [0.0, 0.0, 0.17]
                self.begin("retreat")
            return self.goto(self.drop, -1.0)
        if self.stage == "retreat":
            if self.near(self.retreat, radius=0.045, timeout=60):
                if check_obj_any_counter_contact(self.env, "obj"):
                    self.close_teacher = DrawerCloseRecoveryTeacher(self.adapter)
                    self.begin("close")
                else:
                    self.attempt += 1
                    self.begin("plan")
            return self.goto(self.retreat, -1.0)
        if closed(self.env.drawer.get_door_state(self.env)):
            return self.goto(self.retreat + self.close_teacher.front * 0.17, -1.0)
        return self.close_teacher.action()


class FrontalDrawerFetchTeacher(DrawerFetchTeacher):
    """Enter through the exposed drawer front and clear the counter before lifting."""

    def __init__(self, adapter):
        super().__init__(adapter)
        frame = self.env.sim.data.get_body_xmat(self.env.drawer.root_body)
        self.front = -frame[:, 1].copy()

    def grasp_pose(self, pos, corners):
        self.source_xyz = pos.copy()
        center = corners.mean(0)
        front_end = (corners @ self.front).max() - (center @ self.front)
        extension = min(front_end * 0.55, 0.06)
        axis = -self.front - [0.0, 0.0, 0.18 if self.attempt % 3 else 0.12]
        axis /= np.linalg.norm(axis)
        guide = np.array([0.0, 0.0, 1.0])
        lateral = guide - axis * (axis @ guide)
        lateral /= np.linalg.norm(lateral)
        if self.attempt % 3 == 2:
            lateral = np.cross(axis, lateral)
        if lateral @ self.arm.ref_ori_mat[:, 0] < 0:
            lateral *= -1
        self.rotation = np.column_stack((lateral, np.cross(axis, lateral), axis))
        z = (corners[:, 2].max() + corners[:, 2].min()) / 2 + 0.012
        self.target = np.r_[center[:2], z] + self.front * extension
        self.pregrasp = self.target + self.front * 0.19
        self.source_z = float(pos[2])

    def lift_waypoint(self):
        return self.target + self.front * 0.18 + [0.0, 0.0, 0.02]

    def action(self):
        if self.stage not in ("lift", "raise"):
            return super().action()
        self.age += 1
        pos, corners = self.tool_geometry()
        grasped = self.env._check_grasp(self.robot.gripper["right"], self.object)
        moved = float((pos - self.source_xyz) @ self.front)
        if self.stage == "lift":
            if self.age > 40 and not grasped and moved < 0.041:
                self.attempt += 1
                self.begin("plan")
            elif self.near(self.lift, radius=0.031, timeout=82) and moved >= 0.04:
                self.clear = self.lift + [0.0, 0.0, 0.23]
                self.begin("raise")
            elif self.age >= 82:
                self.attempt += 1
                self.begin("plan")
            return self.goto(self.lift, 1.0)
        if self.age > 40 and not grasped and pos[2] < self.source_z + 0.085:
            self.attempt += 1
            self.begin("plan")
        elif self.near(self.clear, radius=0.048, timeout=87):
            self.drop = self.destination(pos, corners)
            self.carry = np.r_[self.drop[:2], max(self.clear[2], self.drop[2] + 0.12)]
            self.begin("transport")
            self.counts["transport_attempts"] += 1
        return self.goto(self.clear, 1.0)
