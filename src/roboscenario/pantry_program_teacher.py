"""Reuse the package transfer and drawer skills under a native ordered scorer."""

import numpy as np
from robocasa.utils.env_utils import compute_robot_base_placement_pose
from scipy.spatial.transform import Rotation

from .drawer_teacher import DrawerCloseRecoveryTeacher
from .kitchen_navigation import fixture_footprints, plan_base_poses, screened_pose_transition
from .kitchen_tasks import STATION_PANTRY_CLOSE_TASK
from .pantry_transfer_teacher import OrientedPantryTransferTeacher, SupportedPantryTransferTeacher
from .station_program_teacher import TransferAndCloseTeacher


class PackageStep(SupportedPantryTransferTeacher):
    supported_tasks = (STATION_PANTRY_CLOSE_TASK,)


class OrientedPackageStep(OrientedPantryTransferTeacher):
    supported_tasks = (STATION_PANTRY_CLOSE_TASK,)


class PantryThenDrawerTeacher(TransferAndCloseTeacher):
    supported_tasks = (STATION_PANTRY_CLOSE_TASK,)

    def __init__(self, adapter):
        super().__init__(adapter,reposition=True,withdraw_first=True,native_anchor=True,retrace=True)
        self.counts["package"] = self.transfer.counts

    def make_transfer(self, adapter):
        return PackageStep(adapter)


class RoutedPantryThenDrawerTeacher(PantryThenDrawerTeacher):
    def make_transfer(self, adapter):
        return OrientedPackageStep(adapter)


class PantryThenDrawerHandoffRecovery(RoutedPantryThenDrawerTeacher):
    """Keep qualified handoffs and replan only when the disk approximation finds none."""

    def prepare_drawer_handoff(self):
        super().prepare_drawer_handoff()
        if self.phase!="shut-drawer":
            return
        env = self.adapter.env
        sim = env.sim
        self.drawer_floor,self.drawer_blocks = fixture_footprints(sim.model._model,sim.data._data,
                                                                 clearance_height=.60,preserve_yaw=True)
        base,ori = self.transfer.base.get_base_pose()
        start = np.r_[base[:2],np.arctan2(ori[1,0],ori[0,0])]
        anchor,euler = compute_robot_base_placement_pose(env,ref_fixture=env.drawer)
        view = Rotation.from_euler("xyz",euler).as_matrix()[:2,0]
        side = np.asarray([-view[1],view[0]])
        yaw = np.arctan2(view[1],view[0])
        self.counts["measured_drawer_route_waypoints"] = 0
        for extra_distance,lateral in ((0.,0.),(.09,0.),(.13,.13),(.13,-.13),(.21,.21),(.21,-.21)):
            target = np.r_[anchor[:2]-extra_distance*view+lateral*side,yaw]
            route = plan_base_poses(start,target,self.drawer_floor,self.drawer_blocks,
                                    half=self.transfer.foot_half,offset=self.transfer.foot_offset)
            if route and np.linalg.norm(route[-1][:2]-target[:2])<.14:
                self.measured_drawer_route = route
                self.counts["measured_drawer_route_waypoints"] = len(route)
                self.counts["measured_drawer_goal"] = target.tolist()
                self.phase = "draw-handoff-oriented"
                self.oriented_start = self.tick
                break

    def action(self):
        if self.phase!="draw-handoff-oriented":
            proposed = super().action()
            if self.phase!="draw-handoff-oriented":
                return proposed
            self.drawer = None
            return self.transfer.composite.create_action_vector({"base":[0.,0.,0.],"base_mode":1.,"right_gripper":[-1.]})
        self.tick += 1
        base,ori = self.transfer.base.get_base_pose()
        pose = np.r_[base[:2],np.arctan2(ori[1,0],ori[0,0])]
        route = self.measured_drawer_route
        if self.tick%6==0 and len(route)>1:
            for i in range(min(4,len(route)-1),0,-1):
                reach = route[i]
                if np.linalg.norm(reach[:2]-pose[:2])<.75 and screened_pose_transition(
                    pose,reach,self.drawer_floor,self.drawer_blocks,
                    half=self.transfer.foot_half,offset=self.transfer.foot_offset,
                ):
                    del route[:i]
                    break
        while route and self.tick-self.oriented_start<590:
            point = route[0]
            look = ori.T@[np.cos(point[2]),np.sin(point[2]),0.]
            yaw = float(np.arctan2(look[1],look[0]))
            if abs(yaw)>.115:
                turn = float(np.sign(yaw)*np.clip(1.55*abs(yaw),.23,.46))
                return self.transfer.composite.create_action_vector({"base":[0.,0.,turn],
                                                                      "base_mode":1.,"right_gripper":[-1.]})
            if np.linalg.norm(base[:2]-point[:2])>.05:
                return self.transfer.base_at(point[:2],maximum=.51,grip=-1.)
            route.pop(0)
        self.counts["measured_drawer_route_remaining"] = len(route)
        self.phase = "shut-drawer"
        return super().action()


class DrawerArrivalWrist(DrawerCloseRecoveryTeacher):
    """Leave the stowed carry posture before attempting a lateral push orientation."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.arrival_stage,self.arrival_ticks = "reach-below-clearance",0
        self.counts = {"arrival_position_only_ticks":0,"arrival_pitched_ticks":0}

    def action(self):
        if self.arrival_stage=="standard-contact":
            return super().action()
        arm = self.controller
        handle = self.adapter.env.sim.data.geom_xpos[self.target_id]
        self.arrival_ticks += 1
        if self.arrival_stage=="reach-below-clearance":
            target = handle+self.front*.175+[0.,0.,.13]
            delta = target-arm.ref_pos
            if np.linalg.norm(delta)<.05 or self.arrival_ticks>=78:
                self.arrival_stage,self.arrival_ticks = "angle-into-contact",0
            self.counts["arrival_position_only_ticks"] += 1
            out = np.zeros(len(self.adapter.spec.action_names))
            out[:3] = np.clip(arm.origin_ori.T@delta*9.8,-.57,.57)
            out[slice(*self.parts["right_gripper"])] = 1.
            out[-1] = -1.
            return out
        phase = min(1.,self.arrival_ticks/38)
        target = handle+self.front*(.175-.19*phase)+[0.,0.,.10*(1-phase)]
        self.counts["arrival_pitched_ticks"] += 1
        if self.arrival_ticks>=100:
            self.arrival_stage = "standard-contact"
        return self._arm_at(target,-self.front-[0.,0.,.9-.66*phase])


class PantryThenDrawerWristRecovery(PantryThenDrawerHandoffRecovery):
    def make_drawer(self):
        if self.counts.get("measured_drawer_route_waypoints") and self.counts.get("measured_drawer_route_remaining")==0:
            drawer = DrawerArrivalWrist(self.adapter)
            self.counts["arrival_wrist"] = drawer.counts
            return drawer
        return super().make_drawer()
