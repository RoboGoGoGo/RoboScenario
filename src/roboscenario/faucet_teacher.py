"""Follow a physical faucet lever using its native joint axis and contact geometry."""

import numpy as np
from scipy.spatial.transform import Rotation


class FaucetOpenTeacher:
    def __init__(self, adapter):
        if (adapter.spec.config.task != "TurnOnSinkFaucet"
                or adapter.spec.config.robots != ("PandaOmron",)):
            raise ValueError("Faucet opening needs the native PandaOmron sink task")
        self.env = adapter.env
        self.sink = self.env.sink
        sim = self.env.sim
        self.model, self.data = sim.model._model, sim.data._data
        joint = self.model.joint(f"{self.sink.naming_prefix}handle_joint").id
        self.joint = joint
        child = int(self.model.jnt_bodyid[joint])
        bodies = {child}
        for index in range(child + 1, self.model.nbody):
            if int(self.model.body_parentid[index]) in bodies:
                bodies.add(index)
        self.geoms = [i for i in range(self.model.ngeom)
                      if int(self.model.geom_bodyid[i]) in bodies
                      and (self.model.geom_contype[i] or self.model.geom_conaffinity[i])]
        if not self.geoms:
            raise ValueError("No physical contact geometry moves with the faucet lever")
        robot = self.env.robots[0]
        self.arm = robot.part_controllers["right"]
        self.output = robot.composite_controller
        self.state, self.age = "above", 0
        self.counts = {"lever_attempts": 1, "maximum_native_angle": 0.0}

    def change(self, stage):
        self.state, self.age = stage, 0

    def action(self):
        self.age += 1
        point = self.data.xanchor[self.joint]
        axis = self.data.xaxis[self.joint]
        centers = self.data.geom_xpos[self.geoms]
        vectors = centers - point
        distance = vectors - (vectors @ axis)[:, None] * axis
        chosen = int(np.argmax(np.linalg.norm(distance, axis=1)))
        radial = distance[chosen]
        length = np.linalg.norm(radial)
        if length < 1e-5:
            raise ValueError("Faucet lever has no measurable contact moment arm")
        tangent = np.cross(axis, radial / length)
        action_plane = np.array([0., 0., -1.])
        if self.counts["lever_attempts"] % 2 == 0:
            action_plane = 0.78 * action_plane + 0.40 * tangent
            action_plane /= np.linalg.norm(action_plane)
        finger = radial - action_plane * (radial @ action_plane)
        if np.linalg.norm(finger) < 0.02:
            finger = self.arm.ref_ori_mat[:, 0]
            finger = finger - action_plane * (finger @ action_plane)
        finger = finger / np.linalg.norm(finger)
        if finger @ self.arm.ref_ori_mat[:, 0] < 0:
            finger = -finger
        desired = np.column_stack((finger, np.cross(action_plane, finger), action_plane))
        center = centers[chosen].copy()
        angle = self.sink.get_handle_state(self.env)["handle_joint"]
        if angle < np.pi:
            self.counts["maximum_native_angle"] = max(self.counts["maximum_native_angle"], float(angle))
        approach = center - tangent * 0.066
        if self.state == "above":
            dest = approach + [0., 0., 0.13]
            if self.age >= 62 or np.linalg.norm(dest - self.arm.ref_pos) < 0.035:
                self.change("lower")
        elif self.state == "lower":
            dest = approach + [0., 0., 0.013]
            if self.age >= 50 or np.linalg.norm(dest - self.arm.ref_pos) < 0.025:
                self.change("push")
        else:
            ramp = max(-0.038, 0.066 - self.age * 0.0035)
            delta_height = (0.009, -0.013, 0.022)[(self.counts["lever_attempts"] - 1) % 3]
            dest = center - tangent * ramp + [0., 0., delta_height]
            if self.age >= 66:
                self.counts["lever_attempts"] += 1
                self.change("above")
        shift = self.arm.origin_ori.T @ (dest - self.arm.ref_pos)
        twist = self.arm.origin_ori.T @ Rotation.from_matrix(desired @ self.arm.ref_ori_mat.T).as_rotvec()
        control = np.r_[np.clip(shift * 10, -0.58, 0.58), np.clip(twist * 1.6, -0.55, 0.55)]
        return self.output.create_action_vector({"right": control, "right_gripper": [1.0]})
