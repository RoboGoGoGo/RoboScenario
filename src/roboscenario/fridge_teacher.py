"""Close native cold-storage doors through controlled robot contact."""

import numpy as np
from scipy.spatial.transform import Rotation


class FridgeCloseTeacher:
    """Calculate a push direction from each physical hinge rather than a task label."""

    supported_tasks = ("CloseFridge",)

    def __init__(self, adapter):
        if adapter.spec.config.task not in self.supported_tasks or adapter.spec.config.robots != ("PandaOmron",):
            raise ValueError("Refrigerator closure needs the native PandaOmron contact contract")
        self.adapter = adapter
        self.env = adapter.env
        self.rig = self.env.robots[0]
        self.arm = self.rig.part_controllers["right"]
        self.controls = self.rig.composite_controller
        sim = self.env.sim
        self.m, self.d = sim.model._model, sim.data._data
        self.fixture = self.env.fxtr
        self.doors = []
        for name in self.fixture._fridge_door_joint_names:
            joint = sim.model.joint_name2id(name)
            address = self.m.jnt_qposadr[joint]
            lower, upper = self.m.jnt_range[joint]
            closed = float(np.clip(self.m.qpos0[address], lower, upper))
            body = self.m.jnt_bodyid[joint]
            panels = [i for i in range(self.m.ngeom) if self.m.geom_bodyid[i] == body
                      and self.m.geom_contype[i] and "_door_main" in self.m.geom(i).name]
            if not panels:
                raise ValueError(f"No physical door panel on the hinge {name}")
            panel = max(panels, key=lambda idx: float(np.prod(self.m.geom_size[idx])))
            self.doors.append((joint, address, closed, upper - lower, panel))
        if not self.doors:
            raise ValueError("No supported fresh-food compartment door")
        self.active = None
        self.stage, self.age = "align", 0
        self.counts = {"push_attempts": 0, "closed_doors": 0}

    def _pose(self, row):
        joint, address, closed, _, panel = row
        center = self.d.geom_xpos[panel].copy()
        pivot = self.d.xanchor[joint]
        axis = self.d.xaxis[joint]
        offset = center - pivot
        radial = offset - axis * np.dot(axis, offset)
        toward = np.copysign(1., closed - self.d.qpos[address]) * np.cross(axis, radial)
        toward /= np.linalg.norm(toward)
        point = center + 0.31 * radial - toward * 0.04
        point[2] = np.clip(self.arm.origin_pos[2] + 0.46, center[2] - 0.24, center[2] + 0.18)
        across = np.cross([0., 0., 1.], toward)
        across /= np.linalg.norm(across)
        rotation = np.column_stack((across, np.cross(toward, across), toward))
        return point, toward, rotation

    def action(self):
        remaining = [row for row in self.doors if abs(self.d.qpos[row[1]] - row[2]) > 0.003 * row[3]]
        self.counts["closed_doors"] = len(self.doors) - len(remaining)
        if not remaining:
            return np.zeros(len(self.adapter.spec.action_names))
        if self.active not in remaining:
            self.active = min(remaining, key=lambda row: np.linalg.norm(
                self._pose(row)[0] - self.arm.ref_pos
            ))
            self.stage, self.age = "align", 0
        self.age += 1
        point, toward, rotation = self._pose(self.active)
        away = point - toward * 0.18
        error = Rotation.from_matrix(rotation @ self.arm.ref_ori_mat.T).as_rotvec()
        if self.stage == "align":
            goal = away
            if ((np.linalg.norm(away - self.arm.ref_pos) < 0.055 and np.linalg.norm(error) < 0.7)
                    or self.age >= 100):
                self.stage, self.age = "push", 0
                self.counts["push_attempts"] += 1
        else:
            goal = point + toward * min(0.071, -0.18 + 0.005 * self.age)
            if self.age >= 125:
                self.stage, self.age = "align", 0
        local = self.arm.origin_ori.T
        arm = np.r_[np.clip(local @ (goal - self.arm.ref_pos) * 10.0, -0.63, 0.63),
                    np.clip(local @ error * 1.5, -0.6, 0.6)]
        return self.controls.create_action_vector({"right": arm, "right_gripper": [1.]})
