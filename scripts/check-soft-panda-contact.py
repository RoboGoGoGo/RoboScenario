"""Experimental native Panda/soft-scan contact; never a robot recording.

The full source skin and full-coordinate elastic model are retained. This is
an isolated candidate, not an enabled room interaction or qualified grasp.
"""

import argparse
import copy
import json
import time
from itertools import product
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from roboscenario.flex_grasp_geometry import TetrahedralSections
from roboscenario.household_ik import rotation_error
from roboscenario.material_robot_assets import panda_source
from roboscenario.native_motion import NativeJointPlanner
from roboscenario.robotiq140_mechanism import (
    detailed_robotiq140_knuckle_contacts,
    reference_robotiq140_mechanism,
    reference_robotiq140_pad_path,
)
from roboscenario.soft_scan_scene import SoftScanScene
from roboscenario.tetra_geometry import signed_tet_determinants
from roboscenario.volumetric_mass import configure_native_volume_mass


class SoftPandaCandidate(SoftScanScene):
    def __init__(
        self,
        *,
        gripper="PandaGripper",
        region="leg",
        mechanism="source",
        contacts=None,
        base=(-0.1, -0.5, 0.55),
        young=10000.0,
        minimum_width=0.012,
        folder=None,
    ):
        self.gripper_type = gripper
        self.region = region
        self.mechanism = mechanism
        self.knuckle_contacts = contacts
        self.base_position = np.asarray(base, dtype=float)
        self.young, self.minimum_width = float(young), float(minimum_width)
        if (
            not np.isfinite(self.young)
            or not 1000 <= self.young <= 100000
            or not 0.01 <= self.minimum_width <= 0.10
        ):
            raise ValueError(
                "Choose declared material stiffness and a feasible physical pinch width."
            )
        if (
            self.base_position.shape != (3,)
            or not np.isfinite(self.base_position).all()
            or not 0.2 <= self.base_position[2] <= 1.0
        ):
            raise ValueError("Choose a finite authored base pose with a positive pedestal height.")
        if contacts is not None and mechanism != "reference":
            raise ValueError("The detailed knuckles require the reference linkage candidate.")
        if mechanism == "reference" and gripper != "Robotiq140Gripper":
            raise ValueError("The reference linkage applies only to the 2F-140 candidate.")
        folder = Path(
            folder
            or Path(__file__).resolve().parents[1]
            / "runs/asset-candidates/teddy-soft-regular-grid-v1"
        )
        super().__init__(folder=folder, dof="full", timestep=0.00025)
        self.mass_configuration = None
        if self.manifest.get("nodal_mass_distribution") == "uniform-volume-lumped":
            self.mass_configuration = configure_native_volume_mass(
                self.model, self.data, self.nodes, self.elements, 0.24
            )
        self.joints = [self.model.joint(f"robot0_joint{i}").id for i in range(1, 8)]
        self.qi = self.model.jnt_qposadr[self.joints]
        self.vi = self.model.jnt_dofadr[self.joints]
        self.motors = [self.model.actuator(f"robot0_torq_j{i}").id for i in range(1, 8)]
        if gripper == "PandaGripper":
            actuator_names = [f"gripper0_gripper_finger_joint{i}" for i in (1, 2)]
            finger_names = [f"gripper0_finger_joint{i}" for i in (1, 2)]
            pad_names = [f"gripper0_finger{i}_pad_collision" for i in (1, 2)]
            self.open_positions = np.array([0.04, -0.04])
            self.force_rate, self.motor_limit = 8.0, 2.0
        else:
            actuator_names = ["gripper0_finger_1", "gripper0_finger_2"]
            finger_names = ["gripper0_finger_joint", "gripper0_right_outer_knuckle_joint"]
            pad_names = ["gripper0_left_fingerpad_collision", "gripper0_right_fingerpad_collision"]
            self.open_positions = np.zeros(2)
            self.force_rate, self.motor_limit = 1.0, 0.2
        self.finger_motors = [self.model.actuator(n).id for n in actuator_names]
        self.finger_qpos = [self.model.joint(n).qposadr[0] for n in finger_names]
        self.finger_dofs = [self.model.joint(n).dofadr[0] for n in finger_names]
        self.pads = [self.model.geom(n).id for n in pad_names]
        self.finger_contact_bodies = set(map(int, self.model.geom_bodyid[self.pads]))
        self.site = self.model.site("gripper0_grip_site").id
        self.limits = self.model.jnt_range[self.joints]
        self.kp = np.array([900, 900, 800, 800, 600, 400, 200])
        self.kv = np.array([90, 90, 80, 80, 50, 40, 25])
        self.qdes = np.array([0, 0.19634954, 0, -2.61799388, 0, 2.94159265, 0.78539816])
        self.vdes = np.zeros(7)
        self.data.qpos[self.qi] = self.qdes
        self.data.qpos[self.finger_qpos] = self.open_positions
        self.mj.mj_forward(self.model, self.data)
        pads = self.data.geom_xpos[self.pads]
        closing = pads[1] - pads[0]
        closing /= np.linalg.norm(closing)
        palm = self.data.geom_xpos[self.model.geom("gripper0_hand_collision").id]
        approach = pads.mean(0) - palm
        approach -= closing * (approach @ closing)
        approach /= np.linalg.norm(approach)
        self.grip_basis = self.data.site_xmat[self.site].reshape(3, 3).T @ np.column_stack(
            (closing, np.cross(approach, closing), approach)
        )
        self.orientation = np.diag([1.0, -1.0, -1.0]) @ self.grip_basis.T
        ready = np.array([0.08, -0.13, 1.05 if gripper == "PandaGripper" else 1.0])
        if mechanism == "reference" and region == "torso":
            angle = np.deg2rad(75)
            self.orientation = (
                np.array(
                    [
                        [1, 0, 0],
                        [0, np.cos(angle), -np.sin(angle)],
                        [0, np.sin(angle), np.cos(angle)],
                    ]
                )
                @ np.diag([1.0, -1.0, -1.0])
                @ self.grip_basis.T
            )
            ready = np.array([-0.03, 0.08, 1.03])
        self.scratch = copy.copy(self.data)
        self.jp, self.jr = np.zeros((3, self.model.nv)), np.zeros((3, self.model.nv))
        robot_geoms = [
            g
            for g in range(self.model.ngeom)
            if (self.model.geom(g).name or "").startswith(("robot0_", "gripper0_"))
            and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
        ]
        self.model.geom_group[robot_geoms] = 3
        self.checker = NativeJointPlanner(self.model, self.data, self.joints, robot_geoms)
        initial_checker = NativeJointPlanner(
            self.model, self.data, self.joints, robot_geoms, include_flex=True
        )
        rng = np.random.default_rng(37)
        for attempt in range(41):
            if attempt:
                self.qdes = rng.uniform(self.limits[:, 0] + 0.1, self.limits[:, 1] - 0.1)
            try:
                candidate = self.ik(ready)
            except ValueError:
                continue
            initial_checker.observe(self.data)
            if initial_checker.valid(candidate):
                self.qdes = candidate
                break
        else:
            raise ValueError("No reachable, collision-free initial Panda approach pose.")
        # Initialization only: no arm or object pose writes after time zero.
        self.data.qpos[self.qi] = self.qdes
        self.mj.mj_forward(self.model, self.data)
        closing = self.data.geom_xpos[self.pads[1]] - self.data.geom_xpos[self.pads[0]]
        if abs(closing[0]) / np.linalg.norm(closing) < 0.999:
            raise ValueError(
                "The native opposing pads do not close along the proposed world X axis."
            )
        self.close_force = 0.0
        self.finger_force = np.zeros(2)
        self.hold_required = False
        self.checked_hold_substeps = 0
        self.minimum_hold_pad_force = float("inf")
        self.on_tick = None

    def choose_pinch(self):
        # Search observed, unmodified elastic geometry. The whole open hand
        # must fit; isolated fingertip positions do not establish clearance.
        leg = (
            (self.nodes[:, 0] > 0.035) & (self.nodes[:, 1] < -0.10)
            if self.region == "leg"
            else (abs(self.nodes[:, 0]) < 0.08) & (abs(self.nodes[:, 1]) < 0.10)
        )
        points = self.data.flexvert_xpos[leg]
        site_rotation = self.data.site_xmat[self.site].reshape(3, 3)
        offset_local = site_rotation.T @ (
            self.data.geom_xpos[self.pads].mean(0) - self.data.site_xpos[self.site]
        )
        sections = TetrahedralSections(self.data.flexvert_xpos, self.elements)
        gap = np.linalg.norm(self.data.geom_xpos[self.pads[1]] - self.data.geom_xpos[self.pads[0]])
        gap -= sum(
            abs(self.data.geom_xmat[p].reshape(3, 3).T @ [1, 0, 0]) @ self.model.geom_size[p]
            for p in self.pads
        )
        observed = NativeJointPlanner(
            self.model, self.data, self.joints, sorted(self.checker.robot_geoms), include_flex=True
        )
        closed = None
        if self.mechanism == "reference":
            angles, gaps, offsets = reference_robotiq140_pad_path(self.model, self.data)
            closed = NativeJointPlanner(
                self.model,
                self.data,
                self.joints,
                sorted(self.checker.robot_geoms),
                include_flex=True,
            )
            coupled_qpos = [
                self.model.joint("gripper0_" + name).qposadr[0]
                for name in (
                    "finger_joint",
                    "left_inner_finger_joint",
                    "left_inner_knuckle_joint",
                    "right_outer_knuckle_joint",
                    "right_inner_finger_joint",
                    "right_inner_knuckle_joint",
                )
            ]
        rejected = []
        tilts = (
            (90, 75, 60, 45, 30, 15, 0)
            if self.gripper_type == "PandaGripper"
            else (75, 60, 45, 30, 15, 0, 90)
        )
        for degrees in tilts:
            angle = np.deg2rad(degrees)
            self.orientation = (
                np.array(
                    [
                        [1, 0, 0],
                        [0, np.cos(angle), -np.sin(angle)],
                        [0, np.sin(angle), np.cos(angle)],
                    ]
                )
                @ np.diag([1.0, -1.0, -1.0])
                @ self.grip_basis.T
            )
            pad_offset = self.orientation @ offset_local
            for y, z in product(
                np.linspace(points[:, 1].min() + 0.003, -0.09, 12)
                if self.region == "leg"
                else np.linspace(0.08, -0.06, 12),
                np.linspace(points[:, 2].max(), max(0.855, points[:, 2].min() + 0.02), 10),
            ):
                intervals = sections.intervals([0, y, z], [1, 0, 0])
                for (low, high), offset in product(
                    intervals, (0.0, -0.003, 0.003, -0.006, 0.006, -0.01, 0.01)
                ):
                    width, x = high - low, (high + low) / 2 + offset
                    if not (
                        (0.035 < x < 0.135 if self.region == "leg" else abs(x) < 0.08)
                        and low + 0.002 < x < high - 0.002
                        and self.minimum_width < width < gap - 0.004 - 2 * self.model.flex_radius[0]
                    ):
                        continue
                    if closed is not None:
                        desired_gap = width + 2 * self.model.flex_radius[0]
                        nominal_angle = float(np.interp(desired_gap, gaps[::-1], angles[::-1]))
                        closed_offset = np.array(
                            [np.interp(desired_gap, gaps[::-1], offsets[::-1, k]) for k in range(3)]
                        )
                        pad_offset = self.orientation @ closed_offset
                    target = np.array([x, y, z]) - pad_offset
                    try:
                        goal = self.ik(target)
                    except ValueError:
                        continue
                    contacts = observed.contacts(goal)
                    if not contacts and closed is not None:
                        closed.scratch.qpos[coupled_qpos] = nominal_angle * np.array(
                            [1, 1, -1, -1, 1, -1]
                        )
                        for contact in closed.contacts(goal):
                            if "observed flex surface" not in contact.get("geoms", []):
                                contacts.append(contact)
                                continue
                            names = [n for n in contact["geoms"] if n != "observed flex surface"]
                            if any(
                                int(self.model.geom(n).bodyid[0]) not in self.finger_contact_bodies
                                for n in names
                            ):
                                contacts.append(contact)
                    if not contacts:
                        self.selected_goal = goal.copy()
                        print(
                            json.dumps(
                                dict(
                                    proposal=dict(
                                        center=[x, y, z],
                                        width_m=width,
                                        open_gap_m=float(gap),
                                        tilt_degrees=degrees,
                                    )
                                )
                            ),
                            flush=True,
                        )
                        return target
                    grouped = {}
                    for contact in contacts:
                        key = tuple(contact.get("geoms", [contact.get("reason", "unknown")]))
                        grouped[key] = min(grouped.get(key, 0.0), contact.get("distance_m", -1.0))
                    rejected.append(
                        dict(
                            tilt_degrees=degrees,
                            center=[x, y, z],
                            contacts={str(k): v for k, v in grouped.items()},
                            clearance=min(c.get("distance_m", -1.0) for c in contacts),
                        )
                    )
        raise ValueError(
            f"No clear open-hand pose fits the observed {self.region} candidates: "
            + str(sorted(rejected, key=lambda r: r["clearance"], reverse=True)[:3])
        )

    def build(self, source):
        root = ET.fromstring(super().build(source))
        root.find("worldbody/flexcomp/elasticity").set("young", str(self.young))
        root.find("option").set("solver", "CG")
        ET.SubElement(root, "compiler", angle="radian")
        world = root.find("worldbody")
        world.remove(world.find("body[@name='platen']"))
        root.find("actuator").clear()
        robot = panda_source(gripper=self.gripper_type)
        if self.mechanism == "reference":
            reference_robotiq140_mechanism(robot)
            if self.knuckle_contacts is not None:
                detailed_robotiq140_knuckle_contacts(robot, self.knuckle_contacts)
        robot.find(".//body[@name='robot0_base']").set(
            "pos", " ".join(map(str, self.base_position))
        )
        for site in robot.findall(".//site"):
            site.set("rgba", "0 0 0 0")
        for section in robot:
            if section.tag == "compiler":
                continue
            destination = root.find(section.tag)
            if destination is None:
                destination = ET.SubElement(root, section.tag)
            for child in section:
                destination.append(copy.deepcopy(child))
        ET.SubElement(
            world,
            "geom",
            name="robot_pedestal",
            type="box",
            pos=" ".join(map(str, self.base_position * [1, 1, 0.5])),
            size=f".15 .15 {self.base_position[2] / 2}",
            rgba=".25 .28 .29 1",
        )
        if self.gripper_type == "Robotiq140Gripper":
            for motor in list(root.find("actuator")):
                if motor.get("name", "").startswith("gripper0_"):
                    root.find("actuator").remove(motor)
                    ET.SubElement(
                        root.find("actuator"),
                        "motor",
                        name=motor.get("name"),
                        joint=motor.get("joint"),
                        ctrlrange="-.2 .2",
                        ctrllimited="true",
                        forcerange="-.2 .2",
                        forcelimited="true",
                    )
        for i in (1, 2) if self.gripper_type == "PandaGripper" else ():
            joint = root.find(f".//joint[@name='gripper0_finger_joint{i}']")
            joint.set("damping", "10")
            joint.set("frictionloss", ".1")
            joint.set("armature", ".01")
            motor = root.find(f"actuator/position[@joint='gripper0_finger_joint{i}']")
            root.find("actuator").remove(motor)
            ET.SubElement(
                root.find("actuator"),
                "motor",
                name=motor.get("name"),
                joint=joint.get("name"),
                ctrlrange="-2 2",
                ctrllimited="true",
                forcerange="-2 2",
                forcelimited="true",
            )
        return ET.tostring(root, encoding="unicode")

    def ik(self, target):
        self.scratch.qpos[:] = self.data.qpos
        self.scratch.qpos[self.qi] = self.qdes
        for _ in range(500):
            self.mj.mj_kinematics(self.model, self.scratch)
            self.mj.mj_comPos(self.model, self.scratch)
            ep = target - self.scratch.site_xpos[self.site]
            er = rotation_error(self.orientation, self.scratch.site_xmat[self.site].reshape(3, 3))
            if np.linalg.norm(ep) < 0.001 and np.linalg.norm(er) < 0.01:
                return self.scratch.qpos[self.qi].copy()
            self.mj.mj_jacSite(self.model, self.scratch, self.jp, self.jr, self.site)
            jac = np.r_[self.jp[:, self.vi], 0.25 * self.jr[:, self.vi]]
            dq = jac.T @ np.linalg.solve(jac @ jac.T + 0.0003 * np.eye(6), np.r_[ep, 0.25 * er])
            self.scratch.qpos[self.qi] = np.clip(
                self.scratch.qpos[self.qi] + np.clip(dq, -0.1, 0.1),
                self.limits[:, 0] + 0.01,
                self.limits[:, 1] - 0.01,
            )
        raise ValueError(
            f"No native Panda IK pose: {np.linalg.norm(ep):.4f} m, {np.linalg.norm(er):.4f} rad."
        )

    def metrics(self):
        ratio = (
            signed_tet_determinants(self.data.flexvert_xpos[self.elements]) / self.rest_determinants
        )
        forces = {pad: 0.0 for pad in getattr(self, "pads", [])}
        force = np.empty(6)
        penetrations = set()
        for i, contact in enumerate(self.data.contact[: self.data.ncon]):
            if not np.any(contact.flex >= 0):
                continue
            geom = next((int(g) for g in contact.geom if g >= 0), None)
            if geom is not None and geom not in getattr(self, "pads", []) and contact.dist < 0:
                penetrations.add(self.model.geom(geom).name)
            if contact.efc_address < 0:
                continue
            self.mj.mj_contactForce(self.model, self.data, i, force)
            if force[0] <= 0:
                continue
            if geom is not None:
                forces[geom] = forces.get(geom, 0.0) + float(force[0])
        finger_bodies = getattr(self, "finger_contact_bodies", set())
        supports = {
            self.model.geom(g).name
            for g, normal in forces.items()
            if int(self.model.geom_bodyid[g]) not in finger_bodies and normal > 0.05
        }
        external_penetrations = [
            name
            for name in penetrations
            if int(self.model.geom(name).bodyid[0]) not in finger_bodies
        ]
        return dict(
            finite=bool(
                np.isfinite(self.data.qpos).all()
                and np.isfinite(self.data.qvel).all()
                and np.isfinite(ratio).all()
            ),
            native_warnings=[i for i, w in enumerate(self.data.warning) if w.number],
            inverted_tetrahedra=int((ratio <= 0).sum()),
            minimum_tet_volume_ratio=float(ratio.min()),
            maximum_tet_volume_ratio=float(ratio.max()),
            pad_forces_N=[forces[pad] for pad in self.pads],
            finger_body_normal_forces_N=[
                sum(
                    normal
                    for g, normal in forces.items()
                    if self.model.geom_bodyid[g] == self.model.geom_bodyid[pad]
                )
                for pad in self.pads
            ],
            external_normal_forces_N={
                self.model.geom(g).name: normal
                for g, normal in forces.items()
                if g not in self.pads and normal > 0
            },
            external_supports=sorted(supports),
            nonpad_penetrating_geoms=sorted(penetrations),
            external_penetrating_geoms=sorted(external_penetrations),
            pinned_nodes=int(np.sum(self.model.flex_vertbodyid == 0)),
            object_assistance=bool(self.data.xfrc_applied.any() or self.data.qfrc_applied.any()),
            mass_configuration=getattr(self, "mass_configuration", None),
            mean_height_m=float(self.data.flexvert_xpos[:, 2].mean()),
            minimum_height_m=float(self.data.flexvert_xpos[:, 2].min()),
            time_s=float(self.data.time),
            recording=False,
        )

    def tick(self):
        if self.on_tick is not None:
            self.on_tick()
        for _ in range(40):
            torque = (
                self.kp * (self.qdes - self.data.qpos[self.qi])
                + self.kv * (self.vdes - self.data.qvel[self.vi])
                + self.data.qfrc_bias[self.vi]
            )
            self.data.ctrl[self.motors] = np.clip(
                torque,
                self.model.actuator_ctrlrange[self.motors, 0],
                self.model.actuator_ctrlrange[self.motors, 1],
            )
            desired = (
                np.array([-self.close_force, self.close_force])
                * (1 if self.gripper_type == "PandaGripper" else -1)
                if self.close_force
                else np.clip(
                    (500 if self.gripper_type == "PandaGripper" else 20)
                    * (self.open_positions - self.data.qpos[self.finger_qpos])
                    - 2 * self.data.qvel[self.finger_dofs],
                    -self.motor_limit,
                    self.motor_limit,
                )
            )
            self.finger_force += np.clip(
                desired - self.finger_force,
                -self.force_rate * self.timestep,
                self.force_rate * self.timestep,
            )
            self.data.ctrl[self.finger_motors] = self.finger_force
            checked = self.step()
            if self.hold_required:
                minimum = min(checked["pad_forces_N"])
                self.minimum_hold_pad_force = min(self.minimum_hold_pad_force, minimum)
                if (
                    minimum <= 0.05
                    or checked["external_supports"]
                    or checked["external_penetrating_geoms"]
                ):
                    raise RuntimeError("The continuous native two-pad unsupported hold failed.")
                self.checked_hold_substeps += 1

    def move(self, target, ticks):
        start = self.data.site_xpos[self.site].copy()
        start_rotation = self.data.site_xmat[self.site].reshape(3, 3).copy()
        final_rotation = self.orientation.copy()
        residual = rotation_error(final_rotation, start_rotation)
        angle = np.linalg.norm(residual)
        axis = residual / angle if angle > 1e-10 else np.array([1.0, 0, 0])
        x, y, z = axis
        skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        for i in range(ticks):
            u = (i + 1) / ticks
            weight = 10 * u**3 - 15 * u**4 + 6 * u**5
            turn = angle * weight
            self.orientation = (
                np.eye(3) + np.sin(turn) * skew + (1 - np.cos(turn)) * (skew @ skew)
            ) @ start_rotation
            goal = self.ik(start + (target - start) * weight)
            self.checker.observe(self.data)
            self.checker.dense([self.data.qpos[self.qi], goal])
            self.vdes = (goal - self.qdes) / 0.01
            self.qdes = goal
            self.tick()
        self.orientation = final_rotation
        self.vdes[:] = 0

    def approach(self):
        self.choose_pinch()
        planner = NativeJointPlanner(
            self.model, self.data, self.joints, sorted(self.checker.robot_geoms), include_flex=True
        )
        planned = planner.plan(self.data.qpos[self.qi], self.selected_goal, seconds=8, seed=37)
        path = planned.positions
        differences = np.diff(path, axis=0)
        norms = np.linalg.norm(differences, axis=1)
        directions = differences / np.maximum(norms[:, None], 1e-12)
        corners = [
            0,
            *(np.flatnonzero(np.linalg.norm(np.diff(directions, axis=0), axis=1) > 1e-6) + 1),
            len(path) - 1,
        ]
        segments = [(path[a], path[b]) for a, b in zip(corners[:-1], corners[1:], strict=True)]
        durations = [max(0.5, 1.875 * np.linalg.norm(b - a) / 0.7) for a, b in segments]
        print(
            json.dumps(
                dict(
                    joint_approach=dict(
                        length_rad=float(norms.sum()),
                        seconds=float(sum(durations)),
                        checked=planner.checked,
                        algorithm=planned.algorithm,
                    )
                )
            ),
            flush=True,
        )
        previous = self.data.qpos[self.qi].copy()
        for (start, end), duration in zip(segments, durations, strict=True):
            ticks = int(np.ceil(duration / 0.01))
            for tick in range(ticks):
                u = (tick + 1) / ticks
                weight = 10 * u**3 - 15 * u**4 + 6 * u**5
                goal = start + weight * (end - start)
                self.vdes = (goal - previous) / 0.01
                self.qdes, previous = goal, goal.copy()
                self.tick()
                if (tick + 1) % 50 == 0:
                    print(json.dumps(dict(stage="approach-progress", **self.metrics())), flush=True)
            self.vdes[:] = 0
        self.vdes[:] = 0
        for _ in range(30):
            self.tick()
        if np.max(abs(self.data.qpos[self.qi] - self.qdes)) > 0.01:
            raise ValueError("The native arm did not track its planned approach.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("settle", "pinch", "lift"), default="settle")
    parser.add_argument(
        "--gripper", choices=("PandaGripper", "Robotiq140Gripper"), default="PandaGripper"
    )
    parser.add_argument("--region", choices=("leg", "torso"), default="leg")
    parser.add_argument("--mechanism", choices=("source", "reference"), default="source")
    parser.add_argument("--contacts", type=Path)
    parser.add_argument("--base", nargs=3, type=float, default=(-0.1, -0.5, 0.55))
    parser.add_argument("--young", type=float, default=10000.0)
    parser.add_argument("--minimum-width", type=float, default=0.012)
    parser.add_argument("--close-force", type=float)
    parser.add_argument("--physical-asset", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    scene = None
    stages = []
    started = time.monotonic()
    try:
        scene = SoftPandaCandidate(
            gripper=args.gripper,
            region=args.region,
            mechanism=args.mechanism,
            contacts=args.contacts,
            base=args.base,
            young=args.young,
            minimum_width=args.minimum_width,
            folder=args.physical_asset,
        )

        def report(name):
            result = dict(stage=name, **scene.metrics())
            stages.append(result)
            print(json.dumps(result), flush=True)

        report("initial")
        for _ in range(30):
            scene.tick()
        report("settled")
        if args.stage in ("pinch", "lift"):
            scene.approach()
            report("approached")
            scene.close_force = (
                args.close_force
                if args.close_force is not None
                else (1.0 if args.gripper == "PandaGripper" else 0.15)
            )
            if not 0 < scene.close_force <= scene.motor_limit:
                raise ValueError("Keep the native finger drive within its declared actuator limit.")
            for _ in range(60):
                scene.tick()
            report("pinched")
        if args.stage == "lift":
            scene.move(scene.data.site_xpos[scene.site] + [0, -0.22, 0.22], 180)
            for _ in range(100):
                scene.tick()
            report("lifted")
        receipt = dict(
            candidate_only=True,
            gripper=args.gripper,
            mechanism=args.mechanism,
            authored_base_position_m=scene.base_position.tolist(),
            authored_young_pa=scene.young,
            minimum_pinch_width_m=scene.minimum_width,
            region=args.region,
            stage=args.stage,
            results=stages,
            wall_seconds=time.monotonic() - started,
            recording=False,
            qualified_robot_grasp=False,
            public_profile_enabled=False,
        )
        (args.output / "diagnostic.json").write_text(json.dumps(receipt, indent=2) + "\n")
    except Exception as error:
        (args.output / "diagnostic.json").write_text(
            json.dumps(
                dict(
                    candidate_only=True,
                    completed=False,
                    stage=args.stage,
                    results=stages,
                    error=str(error),
                    recording=False,
                    qualified_robot_grasp=False,
                    public_profile_enabled=False,
                ),
                indent=2,
            )
            + "\n"
        )
        raise
    finally:
        if scene is not None:
            scene.close()


if __name__ == "__main__":
    main()
