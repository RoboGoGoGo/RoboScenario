"""Compose two physical skills using native task-state transitions."""

import numpy as np
from scipy.spatial.transform import Rotation

from .cookware_transfer_teacher import CookwareTransferTeacher
from .drawer_teacher import DrawerCloseRecoveryTeacher
from .kitchen_navigation import fixture_footprints, plan_route
from .kitchen_tasks import STATION_TRANSFER_CLOSE_TASK


class MugStep(CookwareTransferTeacher):
    supported_tasks = (STATION_TRANSFER_CLOSE_TASK,)


class TransferAndCloseTeacher:
    supported_tasks = (STATION_TRANSFER_CLOSE_TASK,)

    def __init__(self, adapter, *, reposition=False, withdraw_first=False, native_anchor=False,
                 retrace=False):
        self.adapter = adapter
        self.transfer = self.make_transfer(adapter)
        self.drawer = None
        self.phase = "transfer"
        self.counts = {"transition_tick": None}
        self.tick = 0
        self.reposition = reposition
        self.withdraw_first = withdraw_first
        self.native_anchor = native_anchor
        self.retrace = retrace
        self.route = []
        self.handoff_heading = None
        self.transfer_path = []

    def make_transfer(self, adapter):
        return MugStep(adapter,recover_reach=True,carry_contact=True,carry_route=True,reorient=True)

    def make_drawer(self):
        return DrawerCloseRecoveryTeacher(self.adapter)

    def record_transfer_pose(self):
        position, orientation = self.transfer.base.get_base_pose()
        point = position[:2].copy()
        heading = orientation[:2, 0].copy()
        if (not self.transfer_path or np.linalg.norm(self.transfer_path[-1][0] - point) >= .045
                or self.transfer_path[-1][1] @ heading < .996):
            self.transfer_path.append((point, heading))

    def prepare_retrace(self):
        point = self.transfer.base.get_base_pose()[0][:2]
        self.reverse_path = []
        for target in reversed(self.transfer_path):
            self.reverse_path.append(target)
            if np.linalg.norm(target[0] - point) >= .52:
                break
        self.counts["reverse_waypoints"] = len(self.reverse_path)
        self.retract_goal = self.transfer.ctrl.ref_pos + [0., 0., .14]
        self.phase = "drawer-lift-away"

    def turn_base(self, angle):
        return self.transfer.composite.create_action_vector({
            "base": [0., 0., float(np.clip(1.4 * angle, -.48, .48))],
            "base_mode": 1., "right_gripper": [-1.],
        })

    def prepare_drawer_handoff(self):
        native = self.adapter.env
        sim = native.sim
        drawer = native.drawer
        frame = sim.data.get_body_xmat(drawer.root_body)
        handle = sim.data.get_geom_xpos(f"{drawer.name}_door_handle_reg_main").copy()
        front, side = -frame[:2, 1], frame[:2, 0]
        self.drawer_handle = handle
        base, _ = self.transfer.base.get_base_pose()
        height, radius = (1.07, 0.28) if self.withdraw_first or self.retrace else (0.60, 0.22)
        floor, obstacles = fixture_footprints(sim.model._model, sim.data._data, clearance_height=height)
        paths = []
        candidates = [(handle[:2] + 0.60 * front + along * side, None) for along in (-0.14, 0.0, 0.14)]
        if self.native_anchor:
            from robocasa.utils.env_utils import compute_robot_base_placement_pose

            preferred, angles = compute_robot_base_placement_pose(native, ref_fixture=drawer)
            heading = Rotation.from_euler("xyz", angles).as_matrix()[:, 0][:2]
            candidates = [(preferred[:2] + distance * front, heading) for distance in (0.0, .08, .16)] + candidates
        for target, heading in candidates:
            path = plan_route(base[:2], target, floor, obstacles, radius=radius)
            if path and np.linalg.norm(path[-1] - target) <= 0.14:
                length = sum(np.linalg.norm(b - a) for a, b in zip(path, path[1:]))
                paths.append((heading is None, length, path, heading))
        if paths:
            _, _, self.route, self.handoff_heading = min(paths, key=lambda row: row[:2])
            self.phase = "drawer-transit"
            self.counts["handoff_waypoints"] = len(self.route)
            return
        self.phase = "shut-drawer"

    def action(self):
        self.tick += 1
        if self.phase == "transfer":
            if not self.adapter.env.transfer_phase_completed:
                if self.retrace:
                    self.record_transfer_pose()
                return self.transfer.action()
            self.counts["transition_tick"] = self.tick
            self.phase = "shut-drawer"
            if self.retrace:
                self.prepare_retrace()
            elif self.withdraw_first:
                base, _ = self.transfer.base.get_base_pose()
                self.withdraw_goal = base[:2] + 0.38 * self.transfer.outward[:2]
                self.phase = "drawer-withdraw"
            elif self.reposition:
                self.prepare_drawer_handoff()
        age = self.tick - self.counts["transition_tick"]
        if self.phase == "drawer-lift-away":
            if np.linalg.norm(self.retract_goal - self.transfer.ctrl.ref_pos) > .035 and age < 45:
                return self.transfer.action_at(self.retract_goal, -1.)
            self.phase = "drawer-retrace"
        if self.phase == "drawer-retrace":
            base, ori = self.transfer.base.get_base_pose()
            while self.reverse_path and age < 235:
                point, heading = self.reverse_path[0]
                aim = ori.T @ np.r_[heading, 0.]
                angle = float(np.arctan2(aim[1], aim[0]))
                if abs(angle) > .115:
                    return self.turn_base(angle)
                if np.linalg.norm(point - base[:2]) > .058:
                    return self.transfer.base_at(point, maximum=.38, grip=-1.)
                self.reverse_path.pop(0)
            self.counts["reverse_waypoints_remaining"] = len(self.reverse_path)
            self.prepare_drawer_handoff()
        if self.phase == "drawer-withdraw":
            base, _ = self.transfer.base.get_base_pose()
            if np.linalg.norm(self.withdraw_goal - base[:2]) > .055 and age < 110:
                return self.transfer.base_at(self.withdraw_goal, maximum=.42, grip=-1.)
            self.prepare_drawer_handoff()
        if self.phase == "drawer-transit":
            base, _ = self.transfer.base.get_base_pose()
            while self.route and np.linalg.norm(self.route[0] - base[:2]) <= .064:
                self.route.pop(0)
            if self.route and age < (460 if self.retrace else 360):
                return self.transfer.base_at(self.route[0], maximum=.43, grip=-1.)
            self.phase = "drawer-face"
        if self.phase == "drawer-face":
            base, ori = self.transfer.base.get_base_pose()
            heading = self.drawer_handle[:2] - base[:2] if self.handoff_heading is None else self.handoff_heading
            aim = ori.T @ np.r_[heading, 0.]
            angle = float(np.arctan2(aim[1], aim[0]))
            if abs(angle) > .21 and age < (510 if self.retrace else 430):
                return self.turn_base(angle)
            self.phase = "shut-drawer"
        if self.drawer is None:
            self.drawer = self.make_drawer()
        return self.drawer.action()
