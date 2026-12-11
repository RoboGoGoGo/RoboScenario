"""Try appliance-relative wrist paths observed in real successful native rollouts."""

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen_teachers import MicrowavePressTeacher


def verified_templates(record):
    if (record.get("schema")!="roboscenario-appliance-contact-template-v1"
            or record.get("task")!="TurnOnMicrowave"):
        raise ValueError("Missing native appliance contact template schema")
    templates = []
    for row in record["replay_templates"]:
        raw = row["poses"]
        offsets = np.asarray([pose["position_m"] for pose in raw])
        rotations = np.asarray([pose["rotation"] for pose in raw])
        ticks = [pose["tick"] for pose in raw]
        if (not 4<=len(raw)<=9 or offsets.shape!=(len(raw),3) or rotations.shape!=(len(raw),3,3)
                or not np.isfinite(offsets).all() or not np.isfinite(rotations).all()
                or not np.all(np.linalg.norm(offsets,axis=1)<.32) or np.linalg.norm(offsets[-1])>.05
                or not np.allclose(rotations@rotations.transpose(0,2,1),np.eye(3),atol=1.e-5)
                or not np.allclose(np.linalg.det(rotations),1,atol=1.e-5)
                or ticks[-1]!=row["switch_tick"] or sorted(set(ticks))!=ticks):
            raise ValueError("Reference poses do not define a timestamped near-contact motion")
        templates.append((row["layout"],offsets,rotations))
    if not templates:
        raise ValueError("Need a successfully replayed native contact path")
    return templates


class RetargetedMicrowaveTeacher(MicrowavePressTeacher):
    supported_tasks = ("TurnOnMicrowave",)

    def __init__(self, adapter, *, templates):
        super().__init__(adapter)
        self.templates = templates
        self.sim = self.adapter.env.sim
        self.frame = self.sim.data.get_body_xmat(self.fixture.root_body).copy()
        self.stage = "align-template"
        self.index,self.age,self.attempt = 0,0,0
        self.counts = {"template_retries":0,"waypoints_reached":0,"waypoint_timeouts":0}

    def action(self):
        arm = self.controller
        button = self.sim.data.geom_xpos[self.target_id].copy()
        layout,positions,rotations = self.templates[self.attempt%len(self.templates)]
        self.counts["active_reference_layout"] = layout
        self.age += 1
        index = min(self.index,len(positions)-1)
        point = positions[index].copy()
        point[0] += (0.,0.,.008,-.008)[self.attempt%4]
        desired = self.frame@rotations[index]
        on = bool(self.fixture.get_state()["turned_on"])
        if on:
            self.stage = "retreat"
            point = self.frame.T@(self.front*.24)
        elif self.stage=="align-template":
            point = positions[0]+[0.,-.075,.06]
        elif self.stage=="press-template":
            point[1] += min(.012,.001*self.age)
        elif self.stage=="withdraw-template":
            point = positions[0]+[0.,-.11,.065]
        goal = button+self.frame@point
        translation = goal-arm.ref_pos
        twist = Rotation.from_matrix(desired@arm.ref_ori_mat.T).as_rotvec()
        if not on:
            if self.stage=="align-template" and ((np.linalg.norm(translation)<.049 and np.linalg.norm(twist)<.55)
                                                   or self.age>66):
                self.stage,self.age = "follow-template",0
            elif self.stage=="follow-template" and (np.linalg.norm(translation)<.017 or self.age>27):
                self.index += 1
                self.age = 0
                self.counts["waypoints_reached" if np.linalg.norm(translation)<.017 else "waypoint_timeouts"] += 1
                if self.index>=len(positions):
                    self.stage = "press-template"
            elif self.stage=="press-template" and self.age>=24:
                self.stage,self.age = "withdraw-template",0
            elif self.stage=="withdraw-template" and self.age>=20:
                self.stage,self.index,self.age = "align-template",0,0
                self.attempt += 1
                self.counts["template_retries"] = self.attempt
        action = np.zeros(len(self.adapter.spec.action_names))
        action[:3] = np.clip(arm.origin_ori.T@translation*11.,-.64,.64)
        action[3:6] = np.clip(arm.origin_ori.T@twist*1.75,-.64,.64)
        action[slice(*self.parts["right_gripper"])] = 1.
        action[-1] = -1.
        return action
