"""Gather native package demos using their geometry and measured opposing pads."""

import numpy as np
from robocasa.utils.env_utils import compute_robot_base_placement_pose
from robocasa.utils.object_utils import check_obj_fixture_contact
from robosuite.utils.transform_utils import mat2euler
from scipy.spatial.transform import Rotation

from .cookware_transfer_teacher import CookwareTransferTeacher
from .kitchen_navigation import (
    fixture_footprints,
    plan_base_poses,
    planar_drive_command,
    screened_pose_transition,
)
from .kitchen_tasks import STATION_PANTRY_TASK


class PantryTransferTeacher(CookwareTransferTeacher):
    supported_tasks = (STATION_PANTRY_TASK,)

    def __init__(self, adapter):
        super().__init__(adapter,recover_reach=True,carry_contact=True,carry_route=True,
                         reorient=True,plan_aisle=True,source_recovery=True)
        self.sim = self.env.sim
        gripper = self.robot.gripper["right"].important_geoms
        self.pads = [[self.sim.model.geom_name2id(name) for name in gripper[side]]
                     for side in ("left_fingerpad","right_fingerpad")]

    def pick_point(self):
        body = self.env.obj_body_id["obj"]
        pos = self.geom.body_xpos[body]
        up = self.geom.body_xmat[body].reshape(3,3)[:,2]
        h = self.env.package.size[2]
        level = (.62,.51,.75)[self.attempt%3]
        return pos+up*max(.026,h*level)

    def configure_grasp(self, pos):
        ctrl = self.ctrl
        left,right = [self.geom.geom_xpos[ids].mean(0) for ids in self.pads]
        separation = ctrl.ref_ori_mat.T@(right-left)
        across_local = np.r_[separation[:2],0.]
        across_local /= max(1.e-8,np.linalg.norm(across_local))
        down_local = np.array([0.,0.,1.])
        if np.linalg.norm(across_local)<.99:
            raise ValueError("Opposing gripper pads are not distinguishable")
        pad_frame = np.column_stack((across_local,np.cross(down_local,across_local),down_local))

        if self.env.package.shape=="carton":
            index = 1  # The authored Y dimension is the narrow pinch direction.
            target_axis = self.geom.body_xmat[self.env.obj_body_id["obj"]].reshape(3,3)[:,index].copy()
        else:
            _,base_frame = self.base.get_base_pose()
            target_axis = base_frame[:,1] if self.attempt%2==0 else base_frame[:,0]
        target_axis = np.r_[target_axis[:2],0.]
        target_axis /= max(1.e-8,np.linalg.norm(target_axis))
        if np.linalg.norm(target_axis)<.99:
            _,base_frame = self.base.get_base_pose()
            target_axis = base_frame[:,1].copy()
        if target_axis@(ctrl.ref_ori_mat@across_local)<0:
            target_axis *= -1
        down = np.array([0.,0.,-1.])
        self.rotation = np.column_stack((target_axis,np.cross(down,target_axis),down))@pad_frame.T
        local_center = ctrl.ref_ori_mat.T@((left+right)/2-ctrl.ref_pos)
        self.grasp = self.pick_point()-self.rotation@local_center
        self.approach = self.grasp+[0.,0.,.15]

    def base_at(self, goal, *, maximum, grip):
        origin,orientation = self.base.get_base_pose()
        offset = goal-origin[:2]
        norm = np.linalg.norm(offset)
        desired = offset/max(norm,1.e-8)*np.clip(4*norm,0.35,max(.35,maximum)) if norm>.027 else np.zeros(2)
        axes = self.sim.data.xaxis[self.base.joint_index[:2],:2].T
        turn = mat2euler(orientation)[2]-mat2euler(self.base.init_ori)[2]
        drive = np.clip(planar_drive_command(desired,axes,turn),-.58,.58)
        return self.composite.create_action_vector({"base":[*drive,0.],"base_mode":1.,"right_gripper":[grip]})


class SupportedPantryTransferTeacher(PantryTransferTeacher):
    """Keep possession until the base arrives and the target surface supports the package."""

    oriented_obstacles = False

    def __init__(self, adapter):
        super().__init__(adapter)
        self.support_ticks = 0

    def parking_proposals(self, anchor, aim, position):
        yaw = float(np.arctan2(aim[1],aim[0]))
        for stand_off in (0.,.08,.15):
            yield np.r_[anchor[:2]-aim[:2]*stand_off,yaw]

    def choose_aisle(self, position):
        model,data = self.sim.model._model,self.sim.data._data
        self.floor,self.obstacles = fixture_footprints(model,data,clearance_height=.60,
                                                       preserve_yaw=self.oriented_obstacles)
        origin,orientation = self.base.get_base_pose()
        foot = model.geom(self.robot.robot_model.base.naming_prefix+"pedestal_feet_col").id
        frame = data.geom_xmat[foot].reshape(3,3)
        midpoint = data.geom_xpos[foot]+frame@model.geom_aabb[foot,:3]
        self.foot_half = (np.abs(orientation.T@frame)@model.geom_aabb[foot,3:])[:2]
        self.foot_offset = (orientation.T@(midpoint-origin))[:2]
        self.pick_yaw = float(np.arctan2(orientation[1,0],orientation[0,0]))
        anchor,euler = compute_robot_base_placement_pose(self.env,ref_fixture=self.env.prep_counter)
        aim = Rotation.from_euler("xyz",euler).as_matrix()[:,0]
        start = np.r_[position[:2],self.pick_yaw]
        for index,target in enumerate(self.parking_proposals(anchor,aim,position)):
            route = plan_base_poses(start,target,self.floor,self.obstacles,half=self.foot_half,offset=self.foot_offset)
            if route and np.linalg.norm(target[:2]-route[-1][:2])<.14:
                self.route = route
                self.counts["route_waypoints"] = len(route)
                self.counts["planned_destination_m"] = target.tolist()
                if self.oriented_obstacles:
                    self.counts["parking_proposals_tested"] = index+1
                return True
        self.counts["route_waypoints"] = 0
        return False

    def package_position(self):
        return self.geom.body_xpos[self.env.obj_body_id["obj"]].copy()

    def set_package_destination(self, pose):
        pos = self.package_position()
        p0,px,py,pz = self.env.prep_counter.get_ext_sites(relative=False)
        dest = p0[:2].copy()
        for axis in (px[:2]-p0[:2],py[:2]-p0[:2]):
            length = np.linalg.norm(axis)
            unit = axis/length
            margin = min(.18,.36*length)
            dest += unit*np.clip((pose[:2]-p0[:2])@unit,margin,length-margin)
        self.destination = np.r_[dest,pz[2]-.009]
        self.rotation = self.ctrl.ref_ori_mat.copy()
        # Preserve the attained carry orientation rather than asking for the original
        # world-fixed grasp frame after rotating the mobile base.
        self.above_target = np.r_[self.destination[:2],max(pz[2]+.14,pos[2])]+(self.ctrl.ref_pos-pos)
        self.outward = np.r_[pose[:2]-dest,0.]
        self.outward /= max(1.e-8,np.linalg.norm(self.outward))
        self.begin("above-package-target")

    def action(self):
        if self.stage == "bring-to-station":
            self.age += 1
            position,orientation = self.base.get_base_pose()
            actual = np.r_[position[:2],np.arctan2(orientation[1,0],orientation[0,0])]
            if self.age%6==0 and len(self.route)>=2:
                for i in range(min(4,len(self.route)-1),0,-1):
                    point = self.route[i]
                    if np.linalg.norm(point[:2]-actual[:2])<=.78 and screened_pose_transition(
                        actual,point,self.floor,self.obstacles,half=self.foot_half,offset=self.foot_offset,
                    ):
                        self.route = self.route[i:]
                        self.counts["screened_shortcuts"] = self.counts.get("screened_shortcuts",0)+i
                        break
            while self.route:
                point = self.route[0]
                local = orientation.T@[np.cos(point[2]),np.sin(point[2]),0.]
                yaw = float(np.arctan2(local[1],local[0]))
                if abs(yaw)>.115:
                    turn = float(np.sign(yaw)*np.clip(1.6*abs(yaw),.23,.46))
                    return self.composite.create_action_vector({"base":[0.,0.,turn],"base_mode":1.,"right_gripper":[1.]})
                if np.linalg.norm(point[:2]-position[:2])>.047:
                    return self.base_at(point[:2],maximum=.57,grip=1.)
                self.route.pop(0)
            self.counts["arrived_bearing_pose"] = actual.tolist()
            self.set_package_destination(position)
        if self.stage == "above-package-target":
            self.age += 1
            action = self.action_at(self.above_target,1.)
            if self.age>=70 and np.linalg.norm(self.package_position()[:2]-self.destination[:2])>.11:
                self.counts["above_target_error_m"] = float(np.linalg.norm(self.package_position()[:2]-self.destination[:2]))
            elif np.linalg.norm(self.package_position()[:2]-self.destination[:2])<.055:
                self.begin("load-target-worktop")
            return action
        if self.stage == "load-target-worktop":
            pos = self.package_position()
            self.drop = self.ctrl.ref_pos+(self.destination-pos)*[1.,1.,.9]
            if check_obj_fixture_contact(self.env,"obj",self.env.prep_counter):
                self.support_ticks += 1
            else:
                self.support_ticks = 0
            if self.support_ticks>=4:
                self.counts["releases"] += 1
                self.begin("release")
            return self.action_at(self.drop,1.)
        return super().action()


class OrientedPantryTransferTeacher(SupportedPantryTransferTeacher):
    """Use measured fixture yaw and multiple reachable sides of the destination worktop."""

    oriented_obstacles = True

    def parking_proposals(self, anchor, aim, position):
        yield from super().parking_proposals(anchor,aim,position)
        p0,px,py,_ = self.env.prep_counter.get_ext_sites(relative=False)
        center = (px[:2]+py[:2])/2
        spans = [(px[:2]-p0[:2]),(py[:2]-p0[:2])]
        lengths = [np.linalg.norm(axis) for axis in spans]
        axes = [axis/length for axis,length in zip(spans,lengths,strict=True)]
        proposals = []
        for i,axis in enumerate(axes):
            tangent = axes[1-i]
            for sign in (-1.,1.):
                outer = axis*sign
                yaw = float(np.arctan2(-outer[1],-outer[0]))
                for offset in (0.,-.26,.26):
                    for clearance in (.39,.52):
                        edge = center+outer*(lengths[i]/2+clearance)+tangent*(offset*lengths[1-i])
                        distance = np.linalg.norm(edge-position[:2])
                        proposals.append((distance+.7*abs(offset)+clearance, np.r_[edge,yaw]))
        yield from (proposal for _,proposal in sorted(proposals,key=lambda row:row[0])[:12])
