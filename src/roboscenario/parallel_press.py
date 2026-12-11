"""Calibrate a common contact policy to a second native parallel-jaw robot."""

import numpy as np
from scipy.spatial.transform import Rotation

from .dexterous_press import basis
from .kitchen_navigation import fixture_footprints
from .kitchen_tasks import STATION_CLOSE_TASK


class ParallelJawPressTeacher:
    press_task = ("TurnOnMicrowave",)

    def __init__(self, adapter):
        self.adapter = adapter
        self.native = adapter.env
        if adapter.spec.config.task not in self.press_task or adapter.spec.config.robots not in (
            ("Tiago",), ("PandaOmron",)
        ):
            raise ValueError("This bridge uses a qualified one-channel jaw and a native microwave")
        self.robot = self.native.robots[0]
        self.ctrl = self.robot.part_controllers["right"]
        self.composite = self.robot.composite_controller
        self.gripper = self.robot.gripper["right"]
        if self.gripper.dof != 1 or self.ctrl.input_ref_frame != "base":
            raise ValueError("The native jaw or arm contract does not match the press bridge")
        self.sim = self.native.sim
        self.fixture, target = self.contact_target()
        self.button = self.sim.model.geom_name2id(target)
        frame = self.sim.data.get_body_xmat(self.fixture.root_body)
        self.axis, self.lateral = -frame[:, 1], frame[:, 0]
        names = self.gripper.important_geoms
        self.pads = [self.sim.model.geom_name2id(g) for g in names["left_fingerpad"] + names["right_fingerpad"]]
        self.stage, self.age, self.attempt = "calibrate", 0, 0
        self.fixed = {}
        torso = self.robot.part_controllers.get("torso")
        if torso is not None and getattr(torso, "input_type", None) == "absolute":
            lo, hi = np.asarray(torso.output_min), np.asarray(torso.output_max)
            self.fixed["torso"] = np.clip(2 * (torso.joint_pos - lo) / (hi - lo) - 1, -1, 1)
        head = self.robot.part_controllers.get("head")
        if head is not None and getattr(head, "input_type", None) == "absolute":
            lo, hi = np.asarray(head.output_min), np.asarray(head.output_max)
            self.fixed["head"] = np.clip(2 * (head.joint_pos - lo) / (hi - lo) - 1, -1, 1)

    def contact_target(self):
        return self.native.microwave, f"{self.native.microwave.name}_start_button"

    def target_point(self):
        return self.sim.data.geom_xpos[self.button].copy()

    def action(self):
        self.age += 1
        button = self.target_point()
        pad = self.sim.data.geom_xpos[self.pads].mean(0)
        palm = self.sim.data.get_body_xpos(self.gripper.root_body)
        local_offset = self.ctrl.ref_ori_mat.T @ (pad - self.ctrl.ref_pos)
        settings = {**self.fixed, "right_gripper": [1.0]}
        if self.stage == "calibrate":
            if self.age < 18:
                return self.composite.create_action_vector(settings)
            local_axis = self.ctrl.ref_ori_mat.T @ (pad - palm)
            local_lateral = np.eye(3)[int(np.argmin(np.abs(local_axis)))]
            self.local = basis(local_axis, local_lateral)
            self.stage, self.age = "approach", 0

        roll, height = ((0.0, 0.0), (np.pi / 2, 0.011), (-np.pi / 2, -0.008))[self.attempt % 3]
        rotation = Rotation.from_rotvec(-self.axis * roll).as_matrix() @ basis(-self.axis, self.lateral) @ self.local.T
        drot = Rotation.from_matrix(rotation @ self.ctrl.ref_ori_mat.T).as_rotvec()
        approach = button + self.axis * 0.16 + [0.0, 0.0, height]
        if self.stage == "approach" and (
            (np.linalg.norm(approach - pad) < 0.041 and np.linalg.norm(drot) < 0.7) or self.age >= 72
        ):
            self.stage, self.age = "press", 0
        elif self.stage == "press" and self.age >= 82:
            self.stage, self.age = "retract", 0
        elif self.stage == "retract" and self.age >= 23:
            self.stage, self.age = "approach", 0
            self.attempt += 1
        distance = (max(-0.028, 0.16 - self.age * 0.004) if self.stage == "press"
                    else 0.22 if self.stage == "retract" else 0.16)
        goal = button + self.axis * distance + [0.0, 0.0, height] - rotation @ local_offset
        shift = self.ctrl.origin_ori.T @ (goal - self.ctrl.ref_pos)
        twist = self.ctrl.origin_ori.T @ drot
        settings["right"] = np.r_[np.clip(shift * 10.5, -0.65, 0.65), np.clip(twist * 1.5, -0.65, 0.65)]
        return self.composite.create_action_vector(settings)


class ParallelJawDrawerTeacher(ParallelJawPressTeacher):
    """Reuse the pad-frame mapping to push a sliding fixture on either parallel-jaw body."""

    press_task = ("CloseDrawer", STATION_CLOSE_TASK)

    def __init__(self, adapter):
        super().__init__(adapter)
        self.base = self.robot.part_controllers.get("base")
        self.unmoved = 0
        self.last_fraction = 1.0
        self.moves = 0

    def contact_target(self):
        return self.native.drawer, f"{self.native.drawer.name}_door_handle_reg_main"

    def action(self):
        fraction = min(self.fixture.get_door_state(self.native).values())
        if fraction < self.last_fraction - 0.017:
            self.last_fraction, self.unmoved = float(fraction), 0
        else:
            self.unmoved += 1
        if self.stage == "retract" and self.age == 13 and self.unmoved > 120 and self.moves < 3 and self.base:
            pos, _ = self.base.get_base_pose()
            target = self.sim.data.geom_xpos[self.button]
            shift = np.clip((target - pos) @ self.lateral, -0.22, 0.22)
            self.goal = pos[:2] + self.lateral[:2] * shift + 0.045 * self.axis[:2]
            self.stage, self.age = "shift-base", 0
            self.moves += 1
        if self.stage == "shift-base":
            pos, orientation = self.base.get_base_pose()
            delta = self.goal - pos[:2]
            self.age += 1
            if np.linalg.norm(delta) > 0.025 and self.age < 56:
                relative = orientation.T @ np.r_[delta, 0.0]
                return self.composite.create_action_vector({
                    **self.fixed, "right_gripper": [1.0], "base_mode": 1.0,
                    "base": [*np.clip(relative[:2] * 2.3, -0.29, 0.29), 0.0],
                })
            self.stage, self.age = "retract", 20
        return super().action()


class ProgressDrawerTeacher(ParallelJawDrawerTeacher):
    """Sustain helpful contact and recover increasing side or full-arm reach."""

    def __init__(self, adapter, *, calibrated_drive=False, measured_reach=False):
        super().__init__(adapter)
        self.progress_tick = 0
        self.total_tick = 0
        self.best = 1.0
        self.corrections = 0
        self.correction_target = None
        self.calibrated_drive = calibrated_drive
        self.measured_reach = measured_reach
        self.press_target_error = None
        self.torso = self.robot.part_controllers.get("torso")

    def adjust_torso(self, height_error):
        if self.torso is None or "torso" not in self.fixed or height_error <= .04:
            return
        lo, hi = np.asarray(self.torso.output_min), np.asarray(self.torso.output_max)
        limit = self.sim.model.jnt_range[self.torso.joint_index[0]]
        prefer = np.clip(self.torso.joint_pos + min(.105, height_error*.85), limit[0]+.01, limit[1]-.02)
        self.fixed["torso"] = np.clip(2*(prefer-lo)/(hi-lo)-1, -1, 1)

    def reach_drive(self, local):
        if not self.calibrated_drive:
            return np.clip(local[:2]*2.4, -.28, .28)
        # The measured planar actuator has a breakaway band. Alternating the
        # largest component avoids requesting two sub-threshold translations.
        strongest = int(np.argmax(np.abs(local[:2])))
        command = np.zeros(2)
        command[strongest] = np.sign(local[strongest]) * (.65 if abs(local[strongest]) >= .07 else .52)
        return command

    def action(self):
        self.total_tick += 1
        fraction = min(self.fixture.get_door_state(self.native).values())
        if self.best - fraction > .012:
            self.best, self.progress_tick = fraction, self.total_tick
        if self.stage == "press" and self.age >= 79 and self.total_tick - self.progress_tick < 22:
            self.age = 78
        if self.measured_reach and self.stage == "press":
            error = self.target_point() - self.sim.data.geom_xpos[self.pads].mean(0)
            if self.age == 0 or self.press_target_error is None or np.linalg.norm(error) < np.linalg.norm(
                self.press_target_error
            ):
                self.press_target_error = error
        if self.stage == "retract" and self.age == 12 and self.base and self.corrections < 3:
            if self.total_tick - self.progress_tick > 29:
                pos, _ = self.base.get_base_pose()
                p = self.target_point()
                forward_gap = float((pos - p) @ self.axis)
                forward = float(np.clip(forward_gap - .62, -.07, .17))
                side = float(np.clip((p - pos) @ self.lateral, -.14, .14))
                if self.measured_reach and self.press_target_error is not None:
                    side = float(np.clip(self.press_target_error @ self.lateral, -.19, .19))
                    self.adjust_torso(float(self.press_target_error[2]))
                delta = -self.axis[:2] * forward + self.lateral[:2] * side
                candidate = pos[:2] + delta
                model, data = self.sim.model._model, self.sim.data._data
                floors, obstacles = fixture_footprints(model, data, clearance_height=0.70)
                radius = .25
                if (np.linalg.norm(delta) > .06
                        and any(np.all(candidate >= lo + radius) and np.all(candidate <= hi - radius)
                                for lo, hi in floors)
                        and not any(np.linalg.norm(candidate - np.clip(candidate, lo, hi)) < radius
                                    for lo, hi in obstacles)):
                    self.stage, self.age = "reach-reposition", 0
                    self.corrections += 1
                    self.correction_target = candidate
        if self.stage == "reach-reposition":
            pos, orientation = self.base.get_base_pose()
            delta = self.correction_target - pos[:2]
            self.age += 1
            if np.linalg.norm(delta) > .023 and self.age < 60:
                local = orientation.T @ np.r_[delta, 0.0]
                return self.composite.create_action_vector({
                    **self.fixed, "right_gripper": [1.0], "base_mode": 1.0,
                    "base": [*self.reach_drive(local), 0.0],
                })
            self.stage, self.age, self.progress_tick = "approach", 0, self.total_tick
        return super().action()


class PanelContactDrawerTeacher(ProgressDrawerTeacher):
    """Pick a reachable patch of real drawer panel, not a narrow central pull."""

    def __init__(self, adapter):
        super().__init__(adapter, calibrated_drive=True, measured_reach=True)
        self.axes = np.column_stack((self.axis, self.lateral, [0., 0., 1.]))
        model = self.sim.model._model
        data = self.sim.data._data
        panels = []
        for i, name in enumerate(self.sim.model.geom_names):
            if (name is None or not name.startswith(self.fixture.name+"_door_") or "handle" in name
                    or not (model.geom_contype[i] or model.geom_conaffinity[i])):
                continue
            # Project each actual hull's bounds into the bank's local axes.
            frame = data.geom_xmat[i].reshape(3, 3)
            half = np.abs(self.axes.T @ frame) @ model.geom_aabb[i, 3:]
            if half[0] < .045 and half[1] > .10 and half[2] > .025:
                panels.append((half[1]*half[2], i, half))
        if not panels:
            raise ValueError("No broad physical front panel in the native drawer")
        _, self.panel, self.panel_half = max(panels, key=lambda row: row[0])
        self.patch = None

    def target_point(self):
        model, data = self.sim.model._model, self.sim.data._data
        frame = data.geom_xmat[self.panel].reshape(3, 3)
        center = data.geom_xpos[self.panel] + frame @ model.geom_aabb[self.panel, :3]
        if self.patch is None or (self.stage == "approach" and self.age <= 2):
            pad = self.sim.data.geom_xpos[self.pads].mean(0)
            side = float(np.clip((pad-center) @ self.lateral, -.68*self.panel_half[1], .68*self.panel_half[1]))
            sign = 1 if side >= 0 else -1
            self.patch = self.axes @ [self.panel_half[0], sign*max(abs(side), .079), -.017]
        return center + self.patch
