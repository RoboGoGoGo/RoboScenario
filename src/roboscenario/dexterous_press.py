"""Body-specific contact-point calibration for the GR1 microwave teacher."""

import numpy as np
from scipy.spatial.transform import Rotation


def basis(axis, guide):
    z = axis / np.linalg.norm(axis)
    x = guide - z * (z @ guide)
    if np.linalg.norm(x) < 1e-5:
        raise ValueError("Contact alignment needs two distinct directions")
    x /= np.linalg.norm(x)
    return np.column_stack((x, np.cross(z, x), z))


class DexterousMicrowaveTeacher:
    """Map the same press objective onto the GR1's actual index-finger reach."""

    def __init__(self, adapter):
        self.adapter = adapter
        native = adapter.env
        config = adapter.spec.config
        if config.robots != ("GR1FloatingBody",) or config.task != "TurnOnMicrowave":
            raise ValueError("Dexterous press requires GR1FloatingBody and TurnOnMicrowave")
        self.robot = native.robots[0]
        self.controller = self.robot.part_controllers["right"]
        self.composite = self.robot.composite_controller
        if self.controller.input_ref_frame != "base" or self.robot.gripper["right"].dof != 6:
            raise ValueError("Expected the measured GR1 Cartesian and hand bindings")
        self.fixture = native.microwave
        self.sim = native.sim
        self.target_id = self.sim.model.geom_name2id(f"{self.fixture.name}_start_button")
        names = self.robot.gripper["right"].contact_geoms
        geom = next(name for name in names if name.endswith("R_index_intermediate_link_col"))
        self.index = self.sim.model.geom_name2id(geom)
        frame = self.sim.data.get_body_xmat(self.fixture.root_body)
        self.front, self.lateral = -frame[:, 1], frame[:, 0]
        self.hand = np.array([0.55, 0.55, 0.55, -1.0, 0.3, 0.42])
        self.local_frame = None
        self.rotation = self.controller.ref_ori_mat.copy()
        self.stage = "hand"
        self.age = 0
        self.round = 0

    def _finger(self):
        ctrl = self.controller
        geom = self.sim.data.geom_xpos[self.index].copy()
        ray = geom - ctrl.ref_pos
        return geom + ray * (0.020 / max(float(np.linalg.norm(ray)), 1e-5))

    def action(self):
        self.age += 1
        ctrl = self.controller
        if self.stage == "hand":
            if self.age < 16:
                return self.composite.create_action_vector({"right_gripper": self.hand})
            offset = ctrl.ref_ori_mat.T @ (self._finger() - ctrl.ref_pos)
            guide = np.eye(3)[int(np.argmin(np.abs(offset)))]
            self.local_frame = basis(offset, guide)
            self.stage, self.age = "approach", 0

        button = self.sim.data.geom_xpos[self.target_id].copy()
        outward = self.front
        wrist_roll, lateral = ((0.0, 0.0), (np.pi / 2, 0.007), (-np.pi / 2, -0.007), (np.pi, 0.0))[
            self.round % 4
        ]
        self.rotation = rotation = (
            Rotation.from_rotvec(-outward * wrist_roll).as_matrix()
            @ basis(-outward, self.lateral) @ self.local_frame.T
        )
        tip = self._finger()
        offset = ctrl.ref_ori_mat.T @ (tip - ctrl.ref_pos)
        rotation_error = Rotation.from_matrix(rotation @ ctrl.ref_ori_mat.T).as_rotvec()
        if self.stage == "approach" and (
            (np.linalg.norm(tip - (button + outward * 0.15)) < 0.035
             and np.linalg.norm(rotation_error) < 0.6) or self.age >= 72
        ):
            self.stage, self.age = "press", 0
        elif self.stage == "press" and self.age >= 83:
            self.stage, self.age = "withdraw", 0
        elif self.stage == "withdraw" and self.age >= 23:
            self.stage, self.age = "approach", 0
            self.round += 1
        distance = (
            max(-0.03, 0.15 - 0.004 * self.age) if self.stage == "press"
            else 0.22 if self.stage == "withdraw" else 0.15
        )
        goal = button + outward * distance + self.lateral * lateral - rotation @ offset
        delta = ctrl.origin_ori.T @ (goal - ctrl.ref_pos)
        orientation = ctrl.origin_ori.T @ rotation_error
        action = np.r_[np.clip(delta * 10.0, -0.6, 0.6), np.clip(orientation * 1.4, -0.6, 0.6)]
        return self.composite.create_action_vector({"right": action, "right_gripper": self.hand})


class NavigatingDexterousMicrowaveTeacher(DexterousMicrowaveTeacher):
    """Use native base velocity before engaging the arm when a spawn is far away."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.base = self.robot.part_controllers["base"]
        self.nav_ticks = 0
        self.navigating = True
        self.nav_distances = []

    def action(self):
        if not self.navigating:
            return super().action()
        self.nav_ticks += 1
        position, orientation = self.base.get_base_pose()
        button = self.sim.data.geom_xpos[self.target_id].copy()
        heading = -self.front[:2]
        heading /= np.linalg.norm(heading)
        right = np.array([heading[1], -heading[0]])
        goal = button[:2] + self.front[:2] * 0.56 - right * 0.14
        delta = goal - position[:2]
        distance = float(np.linalg.norm(delta))
        base_x = orientation[:2, 0]
        yaw_error = float(np.arctan2(base_x[0] * heading[1] - base_x[1] * heading[0], base_x @ heading))
        if distance < 0.085 and abs(yaw_error) < 0.18 or self.nav_ticks >= 215:
            self.navigating = False
            return super().action()
        local = orientation.T @ np.r_[delta, 0.0]
        raw = local[:2] * 2.4
        if distance > 0.08:
            raw += 0.20 * local[:2] / max(distance, 1e-5)
        base_command = [*np.clip(raw, -0.67, 0.67), np.clip(1.2 * yaw_error, -0.52, 0.52)]
        self.nav_distances.append(distance)
        return self.composite.create_action_vector({"base": base_command, "base_mode": 1,
                                                    "right_gripper": self.hand})
