"""Acquire an authored horizontal pull with measured opposing physical pads."""

import numpy as np
from scipy.spatial.transform import Rotation

from .drawer_open_teacher import DrawerOpenTeacher
from .kitchen_tasks import STATION_OPEN_TASK


class MeasuredDrawerPullTeacher(DrawerOpenTeacher):
    supported_tasks = (STATION_OPEN_TASK,)

    def __init__(self, adapter):
        super().__init__(adapter)
        if not self.original_pull_ids:
            raise ValueError("The measured grip teacher requires original active pull surfaces")
        sim = adapter.env.sim
        finger = self.robot.gripper["right"].important_geoms
        self.pad_ids = [{sim.model.geom_name2id(n) for n in finger[side]} for side in ("left_fingerpad","right_fingerpad")]
        self.pad_geometry = tuple(sorted(ids) for ids in self.pad_ids)
        self.sim = sim
        self.bilateral = 0
        self.loss_ticks = 0
        self.pull_start_point = None
        self.pinch_axis = None
        self.counts.update(bilateral_contact_ticks=0,successful_grip_transitions=0)

    def pad_frame(self):
        left,right = (self.sim.data.geom_xpos[ids].mean(0) for ids in self.pad_geometry)
        current = self.arm.ref_ori_mat
        axis = current.T@(right-left)
        axis[2] = 0.
        axis /= max(1.e-8,np.linalg.norm(axis))
        if np.linalg.norm(axis)<.99:
            raise ValueError("The pad separation must be measurable in the native tool plane")
        local_forward = np.array([0.,0.,1.])
        local_frame = np.column_stack((axis,np.cross(local_forward,axis),local_forward))
        if self.pinch_axis is None:
            self.pinch_axis = np.array([0.,0.,1.])
            if self.pinch_axis@(current@axis)<0:
                self.pinch_axis *= -1.
        across = self.pinch_axis
        tool_axis = -self.front
        desired = np.column_stack((across,np.cross(tool_axis,across),tool_axis))@local_frame.T
        offset = current.T@((left+right)/2-self.arm.ref_pos)
        return desired,offset

    def contacts(self):
        matched = [False,False]
        for contact in self.sim.data.contact[:self.sim.data.ncon]:
            a,b = contact.geom1,contact.geom2
            for i, pads in enumerate(self.pad_ids):
                if (a in pads and b in self.original_pull_ids) or (b in pads and a in self.original_pull_ids):
                    matched[i] = True
        return matched

    def action(self):
        self.age += 1
        fixture = self.adapter.env
        position = self.sim.data.geom_xpos[self.handle_id].copy()
        stroke = next(iter(self.drawer.get_door_state(fixture).values()))
        self.counts["maximum_observed_open_fraction"] = max(float(stroke),self.counts.get("maximum_observed_open_fraction",0.))
        touches = self.contacts()
        if any(touches):
            self.counts["original_pull_contact_ticks"] += 1
        if all(touches):
            self.counts["bilateral_contact_ticks"] += 1
            self.bilateral += 1
            self.loss_ticks = 0
        else:
            self.bilateral = 0
            self.loss_ticks += 1
        desired,local_pad = self.pad_frame()
        # The optical affordance is at the bar center. A few millimetres of vertical
        # correction let different compliant finger shapes surround the same bar.
        point = position+self.front*(0.,-.006,.006)[self.retry%3]+[0.,0.,(0.,-.006,.006)[(self.retry//3)%3]]
        grasp_point = point-desired@local_pad
        orientation = Rotation.from_matrix(desired@self.arm.ref_ori_mat.T).as_rotvec()
        pregrasp = grasp_point+self.front*.145
        grip = -1.
        if self.stage=="approach":
            goal = pregrasp
            if (self.age>=82 or (np.linalg.norm(self.arm.ref_pos-goal)<.037 and np.linalg.norm(orientation)<.53)):
                self.stage,self.age = "insert",0
        elif self.stage=="insert":
            goal = grasp_point+self.front*max(0.,.14-.0043*self.age)
            if self.age>=35 and (np.linalg.norm(self.arm.ref_pos-grasp_point)<.019 or self.age>=64):
                self.stage,self.age = "grasp",0
                self.counts["grasp_attempts"] += 1
        elif self.stage=="grasp":
            goal,grip = grasp_point,1.
            if self.bilateral>=4 and self.age>=10:
                self.pull_start_point = point.copy()
                self.stage,self.age,self.loss_ticks = "pull",0,0
                self.counts["successful_grip_transitions"] += 1
            elif self.age>=43:
                self.stage,self.age = "withdraw",0
        elif self.stage=="pull":
            end = self.pull_start_point+self.front*min(.50,.0045*self.age)
            goal,grip = end-desired@local_pad,1.
            if self.loss_ticks>=17 or self.age>=132:
                self.stage,self.age = "withdraw",0
        else:
            goal = pregrasp+self.front*.04
            if self.age>=21:
                self.stage,self.age = "approach",0
                self.retry += 1
        shift = self.arm.origin_ori.T@(goal-self.arm.ref_pos)
        twist = self.arm.origin_ori.T@orientation
        arm = np.r_[np.clip(shift*11.,-.61,.61),np.clip(twist*1.65,-.62,.62)]
        return self.controls.create_action_vector({"right":arm,"right_gripper":[grip],"base_mode":-1.})
