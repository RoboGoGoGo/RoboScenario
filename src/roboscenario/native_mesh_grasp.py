"""Privileged native mesh grasp planning and physical actuator diagnostics.

This proposes and executes authored motions; it is not a vision or learned
policy. Callers choose the stock absolute joint-position controller binding.
Object poses, mass, friction and actuator strengths are never edited here.
"""

import mujoco
import numpy as np

from .household_ik import rotation_error
from .mesh_grasp import mesh_contact_grasps
from .native_motion import NativeJointPlanner


class NativeMeshGrasp:
    def __init__(self, env, target="cube_main", *, proposal_opening=0.08, proposal_skip=0):
        self.env, self.robot = env, env.robots[0]
        self.model, self.data = env.sim.model._model, env.sim.data._data
        self.joints = [self.model.joint(name).id for name in self.robot.robot_model.joints]
        self.qids, self.dofs = (
            self.model.jnt_qposadr[self.joints],
            self.model.jnt_dofadr[self.joints],
        )
        self.limits = self.model.jnt_range[self.joints]
        self.site = self.robot.eef_site_id["right"]
        self.body = self.model.body(target).id
        self.geoms = {
            g
            for g in range(self.model.ngeom)
            if self.model.geom_bodyid[g] == self.body
            and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
        }
        self.pads = [
            {self.model.geom(name).id for name in self.robot.gripper["right"].important_geoms[key]}
            for key in ("left_fingerpad", "right_fingerpad")
        ]
        robot_geoms = [
            g
            for g in range(self.model.ngeom)
            if (self.model.geom(g).name or "").startswith(("robot0_", "gripper0_"))
            and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
        ]
        self.robot_geoms = set(robot_geoms)
        self.checker = NativeJointPlanner(
            self.model, self.data, self.joints, robot_geoms, clearance=0
        )
        self.references = []
        self.proposal_opening = proposal_opening
        self.proposal_skip = proposal_skip
        self.ik_data = mujoco.MjData(self.model)
        self.jp, self.jr = np.zeros((3, self.model.nv)), np.zeros((3, self.model.nv))

    def pose(self, position, orientation, source=None):
        scratch = self.ik_data
        scratch.qpos[:] = self.data.qpos if source is None else source
        for _ in range(400):
            mujoco.mj_kinematics(self.model, scratch)
            mujoco.mj_comPos(self.model, scratch)
            ep = np.asarray(position) - scratch.site_xpos[self.site]
            er = rotation_error(orientation, scratch.site_xmat[self.site].reshape(3, 3))
            if np.linalg.norm(ep) < 0.001 and np.linalg.norm(er) < 0.01:
                break
            mujoco.mj_jacSite(self.model, scratch, self.jp, self.jr, self.site)
            jacobian = np.r_[self.jp[:, self.dofs], 0.25 * self.jr[:, self.dofs]]
            delta = jacobian.T @ np.linalg.solve(
                jacobian @ jacobian.T + 0.0003 * np.eye(6), np.r_[ep, 0.25 * er]
            )
            scratch.qpos[self.qids] = np.clip(
                scratch.qpos[self.qids] + np.clip(delta, -0.1, 0.1),
                self.limits[:, 0] + 0.015,
                self.limits[:, 1] - 0.015,
            )
        mujoco.mj_kinematics(self.model, scratch)
        ep = np.asarray(position) - scratch.site_xpos[self.site]
        er = rotation_error(orientation, scratch.site_xmat[self.site].reshape(3, 3))
        return dict(
            joints_rad=scratch.qpos[self.qids].copy(),
            position_error_m=float(np.linalg.norm(ep)),
            orientation_error_rad=float(np.linalg.norm(er)),
        )

    def lift(self, orientation, baseline):
        start = self.data.site_xpos[self.site].copy()
        reference = self.data.qpos[self.qids].copy()
        requested = 0.20
        for tick in range(400):
            target = start + [0, 0, requested * min(1, (tick + 1) / 90)]
            solved = self.pose(target, orientation)
            assert solved["position_error_m"] < 0.004 and solved["orientation_error_rad"] < 0.03
            reference += np.clip(solved["joints_rad"] - reference, -0.015, 0.015)
            self.step(reference, 1)
            error = np.linalg.norm(target - self.data.site_xpos[self.site])
            angle = np.linalg.norm(
                rotation_error(orientation, self.data.site_xmat[self.site].reshape(3, 3))
            )
            if tick >= 90 and error < 0.003 and angle < 0.03:
                if self.evidence()["height_m"] - baseline >= 0.18:
                    break
                requested += 0.05
                if requested > 0.451:
                    raise RuntimeError("The object did not clear the physical lift target.")
        else:
            raise RuntimeError("The arm did not finish the observed Cartesian lift.")
        self.wait(reference, 1, 25)
        return reference

    def evidence(self):
        hit, supports = [False, False], set()
        normal_forces = [0.0, 0.0]
        force = np.empty(6)
        for index, contact in enumerate(self.data.contact[: self.data.ncon]):
            pair = {int(contact.geom1), int(contact.geom2)}
            if not pair.intersection(self.geoms):
                continue
            mujoco.mj_contactForce(self.model, self.data, index, force)
            for index, pads in enumerate(self.pads):
                if pair.intersection(pads):
                    normal_forces[index] += max(0.0, float(force[0]))
                    hit[index] |= bool(force[0] > 0.05)
            other = pair - self.geoms
            for geom in other - self.robot_geoms:
                supports.add(self.model.geom(geom).name)
        return dict(
            pads=hit,
            pad_normal_force_N=normal_forces,
            external_supports=sorted(supports),
            height_m=float(self.data.xipos[self.body, 2]),
        )

    def step(self, joints, grip, *, remember=True):
        joints = np.asarray(joints)
        action = self.robot.composite_controller.create_action_vector(
            {"right": joints, "right_gripper": [grip]}
        )
        self.env.step(action)
        if not np.isfinite(self.data.qpos).all() or any(w.number for w in self.data.warning):
            raise RuntimeError("The native workcell reported invalid physics.")
        if self.data.xfrc_applied.any() or self.data.qfrc_applied.any():
            raise RuntimeError("Object assistance is not allowed.")
        if remember:
            self.references.append((joints.copy(), float(grip)))

    def wait(self, joints, grip, ticks):
        for _ in range(ticks):
            self.step(joints, grip)

    def move(self, goal, grip, *, checked):
        start = self.data.qpos[self.qids].copy()
        if checked:
            self.checker.observe(self.data)
            points = self.checker.plan(start, goal, seconds=2).positions
        else:
            ticks = max(40, int(np.ceil(np.max(abs(goal - start)) / 0.01)))
            points = np.linspace(start, goal, ticks)
        for point in points:
            self.step(point, grip)
        self.wait(goal, grip, 25)
        if np.max(abs(self.data.qpos[self.qids] - goal)) > 0.03:
            raise RuntimeError("The arm did not track its native joint reference.")

    def plan(self):
        self.checker.observe(self.data)
        rotation = self.data.site_xmat[self.site].reshape(3, 3)
        centers = [np.mean([self.data.geom_xpos[g] for g in pads], axis=0) for pads in self.pads]
        axis = rotation.T @ (centers[1] - centers[0])
        axis /= np.linalg.norm(axis)
        y = np.cross([0.0, 0, 1], axis)
        y /= np.linalg.norm(y)
        local = np.column_stack((axis, y, np.cross(axis, y)))
        offset = rotation.T @ (np.mean(centers, axis=0) - self.data.site_xpos[self.site])
        for candidate in mesh_contact_grasps(
            self.model,
            self.data,
            self.body,
            opening=self.proposal_opening,
            limit=max(24, self.proposal_skip + 12),
        )[self.proposal_skip : self.proposal_skip + 12]:
            for tilt in (0, 30, -30, 60, -60):
                for sign in (1, -1):
                    closing = np.asarray(candidate["closing_axis"]) * sign
                    tangent = np.cross([0.0, 0, 1], closing)
                    angle = np.deg2rad(tilt)
                    forward = np.cos(angle) * np.array([0.0, 0, -1]) + np.sin(angle) * tangent
                    orientation = (
                        np.column_stack((closing, np.cross(forward, closing), forward)) @ local.T
                    )
                    position = np.asarray(candidate["center_m"]) - orientation @ offset
                    source, goals = self.data.qpos.copy(), []
                    for point in (position - forward * 0.12, position):
                        solved = self.pose(point, orientation, source)
                        if (
                            solved["position_error_m"] > 0.006
                            or solved["orientation_error_rad"] > 0.05
                            or not self.checker.valid(solved["joints_rad"])
                        ):
                            break
                        goals.append(np.asarray(solved["joints_rad"]))
                        source[self.qids] = goals[-1]
                    if len(goals) == 2:
                        selected = {
                            **candidate,
                            "closing_axis": closing.tolist(),
                            "approach_tilt_degrees": tilt,
                        }
                        if sign < 0:
                            for key in (
                                "contact_points_m",
                                "contact_geoms",
                                "contact_normals",
                                "normal_alignment",
                            ):
                                selected[key] = list(reversed(selected[key]))
                        return selected, orientation, goals
        raise RuntimeError("No reachable native mesh grasp was found in the proposal budget.")
