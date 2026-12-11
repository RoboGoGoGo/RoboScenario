"""Bounded mobile-base and wrist recovery for contact-based data teachers."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_teachers import MicrowavePressTeacher


def limited_vector(value, maximum):
    value = np.asarray(value, dtype=float)
    length = float(np.linalg.norm(value))
    return value * min(1.0, maximum / max(length, 1e-12))


def overhead_press_frame(front, lateral, pitch_deg, roll_deg=0.0):
    """A downward tool axis that keeps the approaching wrist above the target."""
    pitch, roll = np.deg2rad([pitch_deg, roll_deg])
    toward = -np.asarray(front) * np.cos(pitch) - np.array([0., 0., 1.]) * np.sin(pitch)
    across = np.asarray(lateral)
    frame = np.column_stack((across, np.cross(toward, across), toward))
    return Rotation.from_rotvec(toward * roll).as_matrix() @ frame


class ClearanceMicrowaveTeacher(MicrowavePressTeacher):
    """Retry through an inclined corridor when a worktop obstructs a flat wrist."""

    supported_tasks = ("TurnOnMicrowave",)
    poses = ((30.0, 0.0), (28.0, 90.0), (15.0, -90.0), (42.0, 180.0))

    def __init__(self, adapter):
        super().__init__(adapter)
        self.phase = "orient"
        self.age = 0
        self.counts = {"clearance_attempt": 0}

    def action(self):
        point = self.adapter.env.sim.data.geom_xpos[self.target_id].copy()
        pitch, roll = self.poses[self.counts["clearance_attempt"] % len(self.poses)]
        self.rotation = overhead_press_frame(self.front, self.lateral, pitch, roll)
        away = -self.rotation[:, 2]
        ctrl = self.controller
        error = Rotation.from_matrix(self.rotation @ ctrl.ref_ori_mat.T).as_rotvec()
        self.age += 1
        if bool(self.fixture.get_state()["turned_on"]) == self.on:
            goal = point + away * 0.26
        elif self.phase == "orient":
            goal = point + away * 0.185
            if (np.linalg.norm(ctrl.ref_pos - goal) <= 0.05 and np.linalg.norm(error) < 0.5
                    or self.age >= 75):
                self.phase, self.age = "advance", 0
        elif self.phase == "advance":
            goal = point + away * max(-0.027, 0.185 - 0.0045 * self.age)
            if self.age >= 66:
                self.phase, self.age = "withdraw", 0
        else:
            goal = point + away * 0.23
            if self.age >= 21:
                self.phase, self.age = "orient", 0
                self.counts["clearance_attempt"] += 1
        result = np.zeros(len(self.adapter.spec.action_names))
        result[:3] = np.clip(ctrl.origin_ori.T @ (goal - ctrl.ref_pos) * 11.0, -0.65, 0.65)
        result[3:6] = np.clip(ctrl.origin_ori.T @ error * 1.7, -0.65, 0.65)
        result[slice(*self.parts["right_gripper"])] = 1.0
        result[-1] = -1.0
        return result


class OutboardMicrowaveTeacher(ClearanceMicrowaveTeacher):
    """Approach the button from the appliance's outer side with the real pad frame."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.phase = "outboard"
        robot = adapter.env.robots[0]
        pads = robot.gripper["right"].important_geoms
        self.sim = adapter.env.sim
        self.pads = [self.sim.model.geom_name2id(name) for key in ("left_fingerpad","right_fingerpad")
                     for name in pads[key]]

    def action(self):
        point = self.sim.data.geom_xpos[self.target_id].copy()
        center = self.sim.data.get_body_xpos(self.fixture.root_body)
        outward = self.lateral*(1 if (point-center)@self.lateral >= 0 else -1)
        attempt = self.counts["clearance_attempt"]
        pitch,roll = ((19.,0.),(32.,90.),(12.,-90.),(38.,180.))[attempt%4]
        desired = overhead_press_frame(self.front,self.lateral,pitch,roll)
        away = -desired[:,2]
        ctrl = self.controller
        pad = self.sim.data.geom_xpos[self.pads].mean(0)
        pad_local = ctrl.ref_ori_mat.T @ (pad-ctrl.ref_pos)
        self.age += 1
        if bool(self.fixture.get_state()["turned_on"]) == self.on:
            goal = point+away*.25+outward*.08
        elif self.phase == "outboard":
            goal = point+away*.20+outward*(.07+.018*(attempt%2))
            if np.linalg.norm(pad-goal) <= .043 or self.age >= 64:
                self.phase,self.age = "align",0
        elif self.phase == "align":
            goal = point+away*.113
            if np.linalg.norm(pad-goal) <= .033 or self.age >= 52:
                self.phase,self.age = "advance",0
        elif self.phase == "advance":
            goal = point+away*max(-.019,.113-.0035*self.age)
            if self.age >= 80:
                self.phase,self.age = "outboard",0
                self.counts["clearance_attempt"] += 1
        displacement = goal-desired@pad_local-ctrl.ref_pos
        twist = Rotation.from_matrix(desired@ctrl.ref_ori_mat.T).as_rotvec()
        result = np.zeros(len(self.adapter.spec.action_names))
        result[:3] = np.clip(ctrl.origin_ori.T@displacement*10.5,-.62,.62)
        result[3:6] = np.clip(ctrl.origin_ori.T@twist*1.6,-.65,.65)
        result[slice(*self.parts["right_gripper"])] = 1.
        result[-1] = -1.
        return result


class TouchSweepMicrowaveTeacher(ClearanceMicrowaveTeacher):
    """Probe a small physical patch only when the wrist has already reached the button."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.counts["touch_sweeps"] = 0
        self.scanned_after_retry = None

    def action(self):
        target = self.adapter.env.sim.data.geom_xpos[self.target_id].copy()
        on = bool(self.fixture.get_state()["turned_on"]) == self.on
        tool = self.controller
        attempt = self.counts["clearance_attempt"]
        if on:
            return super().action()
        near = np.linalg.norm(tool.ref_pos-target)<.045
        if self.phase == "advance" and self.age>=29 and near and self.scanned_after_retry!=attempt:
            self.phase,self.age = "probe",0
            self.scanned_after_retry = attempt
            self.counts["touch_sweeps"] += 1
        if self.phase != "probe":
            return super().action()
        self.age += 1
        if self.age >= 34:
            self.phase,self.age = "withdraw",0
            return super().action()
        pitch,roll = self.poses[attempt%len(self.poses)]
        frame = overhead_press_frame(self.front,self.lateral,pitch,roll)
        theta = self.age*np.pi/8
        radius = min(.019,.006+self.age*.00055)
        scan = radius*(self.lateral*np.cos(theta)+np.array([0.,0.,1.])*np.sin(theta))
        goal = target+frame[:,2]*.018+scan
        displacement = tool.origin_ori.T @ (goal-tool.ref_pos)
        turn = tool.origin_ori.T @ Rotation.from_matrix(frame@tool.ref_ori_mat.T).as_rotvec()
        action = np.zeros(len(self.adapter.spec.action_names))
        action[:3] = np.clip(displacement*10,-.4,.4)
        action[3:6] = np.clip(turn*1.7,-.58,.58)
        action[slice(*self.parts["right_gripper"])] = 1.
        action[-1] = -1.
        return action


class RecoveringMicrowaveTeacher(MicrowavePressTeacher):
    """Keep a clean first attempt. Retry missed contacts with alternate geometry."""

    def __init__(self, adapter, *, mobile=True):
        super().__init__(adapter)
        self.mobile = mobile
        self.initial_rotation = self.rotation.copy()
        self.base = adapter.env.robots[0].part_controllers["base"]
        self.base_slice = slice(*self.parts["base"])
        self.counts = {"recovery_attempts": 0, "moving_base_ticks": 0}
        self.recovery = None
        self.recovery_ticks = 0
        self.position_goal = None
        self.previous_stage = self.stage
        self.stage_age = 0

    def _arm(self, goal, *, grip=1.0):
        ctrl = self.controller
        rel = ctrl.origin_ori.T
        rot = Rotation.from_matrix(self.rotation @ ctrl.ref_ori_mat.T).as_rotvec()
        result = np.zeros(len(self.adapter.spec.action_names))
        result[:3] = np.clip(rel @ (goal - ctrl.ref_pos) * 11.0, -0.65, 0.65)
        result[3:6] = np.clip(rel @ rot * 1.7, -0.65, 0.65)
        result[slice(*self.parts["right_gripper"])] = grip
        result[-1] = -1.0
        return result

    def _begin(self, cause):
        self.counts["recovery_attempts"] += 1
        self.recovery = "withdraw"
        self.recovery_ticks = 0
        self.cause = cause

    def action(self):
        if bool(self.fixture.get_state()["turned_on"]) == self.on:
            self.recovery = None
            return super().action()
        count = self.counts["recovery_attempts"]
        button = self.adapter.env.sim.data.geom_xpos[self.target_id].copy()
        if self.recovery is None:
            result = super().action()
            if self.stage != self.previous_stage:
                self.stage_age = 0
                self.previous_stage = self.stage
            self.stage_age += 1
            if self.stage_age > (70 if self.stage == "approach" else 79):
                self._begin(self.stage)
            return result

        self.recovery_ticks += 1
        if self.recovery == "withdraw":
            target = button + self.front * 0.235
            if self.recovery_ticks >= 23:
                self.recovery = "reposition" if self.mobile and count <= 2 else "align"
                self.recovery_ticks = 0
                # Reduce side reach for approach stalls. On subsequent contact attempts,
                # approach the same button from the less constrained side of the wrist.
                origin, _ = self.base.get_base_pose()
                p = np.asarray(origin)[:2].copy()
                projected = button[:2] + 0.40 * self.front[:2]
                if self.cause == "press":
                    projected += self.lateral[:2] * (0.07 if count == 1 else -0.09)
                self.position_goal = p + limited_vector(projected - p, 0.15)
                angle = (np.pi / 2, -np.pi / 2, np.pi)[(count - 1) % 3]
                self.rotation = Rotation.from_rotvec(-self.front * angle).as_matrix() @ (
                    self.initial_rotation
                )
            return self._arm(target)

        if self.recovery == "reposition":
            origin, ori = self.base.get_base_pose()
            displacement = self.position_goal - np.asarray(origin)[:2]
            if np.linalg.norm(displacement) < 0.018 or self.recovery_ticks >= 37:
                self.recovery = "align"
                self.recovery_ticks = 0
            else:
                local = np.asarray(ori).T @ np.r_[displacement, 0.0]
                action = np.zeros(len(self.adapter.spec.action_names))
                action[self.base_slice] = [*np.clip(local[:2] * 2.4, -0.22, 0.22), 0.0]
                action[slice(*self.parts["right_gripper"])] = 1.0
                action[-1] = 1.0
                self.counts["moving_base_ticks"] += 1
                return action

        vertical = np.cross(self.front, self.lateral)
        side = (0.0, 0.010, -0.010)[(count - 1) % 3]
        offset = self.lateral * side + vertical * (0.0, 0.009, -0.009)[(count - 1) % 3]
        if self.recovery == "align":
            target = button + offset + self.front * 0.17
            if (
                self.recovery_ticks >= 53
                or np.linalg.norm(target - self.controller.ref_pos) < 0.030
            ):
                self.recovery = "advance"
                self.recovery_ticks = 0
            return self._arm(target)

        distance = max(-0.025, 0.17 - 0.0038 * self.recovery_ticks)
        if self.recovery_ticks >= 81:
            self._begin("press")
        return self._arm(button + self.front * distance + offset)


class CoffeeMachineTeacher(RecoveringMicrowaveTeacher):
    """Reuse the approach/contact/retreat primitive on an actual coffee machine."""

    supported_tasks = ("StartCoffeeMachine",)

    def __init__(self, adapter):
        super().__init__(adapter, mobile=False)

    def appliance_target(self, native):
        machine = native.coffee_machine
        names = [f"{machine.naming_prefix}{button}" for button in machine._start_button_names]
        tip = self.controller.ref_pos
        selected = min(names, key=lambda name: np.linalg.norm(native.sim.data.get_geom_xpos(name) - tip))
        return machine, selected


class CalibratedCoffeeMachineTeacher(CoffeeMachineTeacher):
    """Track the finger pads against the button's measured physical plane."""

    def __init__(self, adapter):
        super().__init__(adapter)
        native = adapter.env
        self.data = native.sim.data
        self.model = native.sim.model
        gripper = native.robots[0].gripper["right"].important_geoms
        self.pad_indices = [self.model.geom_name2id(name)
                            for group in ("left_fingerpad", "right_fingerpad")
                            for name in gripper[group]]
        normal = self.data.geom_xmat[self.target_id].reshape(3, 3)[
            :, int(np.argmin(self.model.geom_size[self.target_id]))
        ].copy()
        if normal @ self.front < 0:
            normal *= -1
        if normal @ self.front >= 0.55:
            self.front = normal
        tangent = self.lateral - self.front * (self.front @ self.lateral)
        tangent /= np.linalg.norm(tangent)
        self.base_rotation = np.column_stack((tangent, np.cross(-self.front, tangent), -self.front))
        self.phase, self.age = "gather", 0
        self.counts = {"calibrated_retries": 0}

    def begin(self, phase):
        self.phase, self.age = phase, 0

    def action(self):
        self.age += 1
        point = self.data.geom_xpos[self.target_id]
        if self.fixture.get_state()["turned_on"]:
            self.rotation = self.controller.ref_ori_mat.copy()
            return self._arm(point + self.front * 0.28 + [0, 0, 0.07])
        pad = self.data.geom_xpos[self.pad_indices].mean(0)
        local_pad = self.controller.ref_ori_mat.T @ (pad - self.controller.ref_pos)
        roll = (0.0, np.pi / 2, -np.pi / 2, np.pi)[self.counts["calibrated_retries"] % 4]
        self.rotation = Rotation.from_rotvec(-self.front * roll).as_matrix() @ self.base_rotation
        if self.phase == "gather":
            if self.age >= 45 or np.linalg.norm(pad - (point + self.front * 0.17)) <= 0.035:
                self.begin("press")
            distance = 0.17
        elif self.phase == "press":
            distance = max(-0.054, 0.17 - 0.0058 * self.age)
            if self.age >= 62:
                self.counts["calibrated_retries"] += 1
                self.begin("withdraw")
        else:
            distance = 0.22
            if self.age >= 18:
                self.begin("gather")
        goal = point + self.front * distance - self.rotation @ local_pad
        return self._arm(goal)
