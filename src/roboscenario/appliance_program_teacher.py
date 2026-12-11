"""Close a drawer and travel to another work zone before pressing a switch."""

import numpy as np
from scipy.spatial.transform import Rotation

from .drawer_teacher import DrawerCloseRecoveryTeacher
from .kitchen_navigation import (
    fixture_footprints,
    plan_base_poses,
    plan_route,
    planar_drive_command,
    screened_pose_transition,
)
from .kitchen_tasks import STATION_DRAWER_MICROWAVE_TASK
from .press_recovery import ClearanceMicrowaveTeacher


class MicrowaveStage(ClearanceMicrowaveTeacher):
    supported_tasks = (STATION_DRAWER_MICROWAVE_TASK,)


class DrawerAndMicrowaveTeacher:
    supported_tasks = (STATION_DRAWER_MICROWAVE_TASK,)

    def __init__(self, adapter, *, measured_footprint=False, drive_recovery=False, travel_tuck=False,
                 world_drive=False, travel_budget=None, lookahead=False):
        self.adapter = adapter
        self.drawer = DrawerCloseRecoveryTeacher(adapter)
        self.phase, self.age = "shut-drawer", 0
        self.robot = adapter.env.robots[0]
        self.base = self.drawer.base
        self.arm = self.drawer.controller
        self.microwave = None
        self.measured_footprint = measured_footprint
        self.drive_recovery = drive_recovery
        self.travel_tuck = travel_tuck
        self.world_drive = world_drive
        self.travel_budget = travel_budget
        self.lookahead = lookahead
        self.counts = {"navigation_waypoints": 0, "drawer_closed_tick": None}
        self.elapsed = 0

    def go(self, phase):
        self.phase, self.age = phase, 0

    def arm_up(self):
        shift = self.arm.origin_ori.T @ (self.withdrawal-self.arm.ref_pos)
        return self.robot.composite_controller.create_action_vector({
            "right": [*np.clip(shift*10, -.45, .45), 0., 0., 0.], "right_gripper": [-1.], "base_mode": -1.,
        })

    def begin_navigation(self):
        from robocasa.utils.env_utils import compute_robot_base_placement_pose

        env = self.adapter.env
        anchor, euler = compute_robot_base_placement_pose(env, ref_fixture=env.microwave)
        self.heading = Rotation.from_euler("xyz", euler).as_matrix()[:2, 0]
        start, orientation = self.base.get_base_pose()
        model, data = env.sim.model._model, env.sim.data._data
        floor, obstacles = fixture_footprints(model, data, clearance_height=.60)
        self.navigation_floor, self.navigation_obstacles = floor, obstacles
        if self.measured_footprint:
            foot_name = self.robot.robot_model.base.naming_prefix + "pedestal_feet_col"
            footprint = model.geom(foot_name).id
            frame = data.geom_xmat[footprint].reshape(3,3)
            center = data.geom_xpos[footprint] + frame @ model.geom_aabb[footprint,:3]
            self.half = (np.abs(orientation.T @ frame) @ model.geom_aabb[footprint,3:])[:2]
            self.offset = (orientation.T @ (center-start))[:2]
            self.counts["footprint_half_m"] = self.half.tolist()
            self.counts["footprint_offset_m"] = self.offset.tolist()
            from_pose = np.r_[start[:2], np.arctan2(orientation[1,0], orientation[0,0])]
            destination_yaw = float(np.arctan2(self.heading[1], self.heading[0]))
        routes = []
        for offset in (0., .08, .16):
            aim = anchor[:2] - offset*self.heading
            if self.measured_footprint:
                route = plan_base_poses(from_pose, np.r_[aim,destination_yaw], floor, obstacles,
                                        half=self.half, offset=self.offset)
            else:
                route = plan_route(start[:2], aim, floor, obstacles, radius=.27)
            if route and np.linalg.norm(route[-1][:2]-aim) <= .15:
                routes.append((offset, route))
        if routes:
            _, self.route = min(routes, key=lambda pair:pair[0])
            self.counts["navigation_waypoints"] = len(self.route)
            self.go("transit")
        else:
            self.go("unreachable")

    def drive(self, dx, dy, yaw=0.):
        return self.robot.composite_controller.create_action_vector({
            "base": [dx, dy, yaw], "base_mode": 1., "right_gripper": [-1.],
        })

    def screen_translation(self, delta):
        if not self.drive_recovery:
            return np.clip(delta[:2]*2.5, -.46, .46)
        # Replay showed subthreshold commands and no fixture contact at stalled waypoints.
        # Maintain a useful command until the measured pose reaches the waypoint.
        distance = np.linalg.norm(delta[:2])
        return delta[:2]/max(1e-9,distance)*np.clip(3.8*distance,.37,.56)

    def translate(self, offset, orientation):
        if not self.world_drive:
            delta = orientation.T @ np.r_[offset,0.]
            return self.drive(*self.screen_translation(delta))
        from robosuite.utils.transform_utils import mat2euler

        sim = self.adapter.env.sim
        joints = self.base.joint_index[:2]
        axes = sim.data.xaxis[joints,:2].T
        turn = float(mat2euler(orientation)[2]-mat2euler(self.base.init_ori)[2])
        desired = self.screen_translation(offset)
        return self.drive(*np.clip(planar_drive_command(desired,axes,turn),-.62,.62))

    def action(self):
        self.age += 1
        self.elapsed += 1
        if self.phase == "shut-drawer":
            if not self.adapter.env.order.first_confirmed:
                return self.drawer.action()
            self.counts["drawer_closed_tick"] = self.elapsed
            self.withdrawal = self.arm.ref_pos + self.drawer.front*.13 + [0., 0., .14]
            if self.travel_tuck:
                self.withdrawal = self.arm.ref_pos.copy()
                self.withdrawal[2] = max(float(self.withdrawal[2])+.12,1.17)
            self.go("arm-withdraw")
        if self.phase == "arm-withdraw":
            if self.age < (80 if self.travel_tuck else 55) and np.linalg.norm(self.withdrawal-self.arm.ref_pos) > .04:
                return self.arm_up()
            if self.travel_tuck:
                base, _ = self.base.get_base_pose()
                pull = base[:2]-self.arm.ref_pos[:2]
                self.withdrawal = self.arm.ref_pos + np.r_[pull/(max(.24,np.linalg.norm(pull)))*.20,0.]
                self.withdrawal[2] = max(self.withdrawal[2],1.15)
                self.go("arm-tuck")
            else:
                self.begin_navigation()
        if self.phase == "arm-tuck":
            if self.age < 65 and np.linalg.norm(self.withdrawal-self.arm.ref_pos) > .04:
                return self.arm_up()
            self.counts["travel_wrist_m"] = self.arm.ref_pos.tolist()
            self.begin_navigation()
        if self.phase == "transit":
            base, orientation = self.base.get_base_pose()
            budget = self.travel_budget or (820 if self.travel_tuck else 550 if self.measured_footprint else 410)
            if self.lookahead and self.age % 6 == 0 and len(self.route) >= 2:
                actual = np.r_[base[:2],np.arctan2(orientation[1,0],orientation[0,0])]
                for idx in range(min(4,len(self.route)-1),0,-1):
                    target = self.route[idx]
                    if np.linalg.norm(target[:2]-actual[:2]) > .75:
                        continue
                    if screened_pose_transition(actual,target,self.navigation_floor,self.navigation_obstacles,
                                                half=self.half,offset=self.offset):
                        self.route = self.route[idx:]
                        self.counts["screened_shortcut_waypoints"] = self.counts.get("screened_shortcut_waypoints",0)+idx
                        break
            while self.route:
                point = self.route[0]
                if self.measured_footprint:
                    heading = orientation.T @ [np.cos(point[2]),np.sin(point[2]),0.]
                    yaw = float(np.arctan2(heading[1],heading[0]))
                    if abs(yaw) > .11 and self.age < budget:
                        rate = np.clip(1.6*yaw,-.44,.44)
                        if self.drive_recovery:
                            rate = np.sign(yaw)*np.clip(abs(rate),.23,.44)
                        return self.drive(0.,0.,float(rate))
                if np.linalg.norm(point[:2]-base[:2]) >= (.045 if self.measured_footprint else .065):
                    break
                self.route.pop(0)
            if self.route and self.age < budget:
                return self.translate(self.route[0][:2]-base[:2],orientation)
            self.counts["navigation_waypoints_remaining"] = len(self.route)
            if self.route:
                self.counts["navigation_position_error_m"] = float(np.linalg.norm(self.route[0][:2]-base[:2]))
            self.go("face-microwave" if not self.route else "unreachable")
        if self.phase == "face-microwave":
            _, orientation = self.base.get_base_pose()
            look = orientation.T @ np.r_[self.heading, 0.]
            yaw = float(np.arctan2(look[1], look[0]))
            if abs(yaw) > .20 and self.age < 105:
                return self.drive(0., 0., float(np.clip(1.35*yaw, -.51, .51)))
            self.microwave = MicrowaveStage(self.adapter)
            self.go("start-microwave")
        if self.phase == "start-microwave":
            return self.microwave.action()
        return self.drive(0., 0.)
