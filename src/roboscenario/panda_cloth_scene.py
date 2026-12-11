"""Experimental full-robot cloth contact scene, separate from recorded tasks.

The towel is unpinned. After initialization, motion uses native joint actuators
only. Cartesian feedback reads native cloth vertices (privileged state), not a
camera policy. The fixed interactive profile passes its shared scripted contact
sequence; that result does not qualify other solver/drive profiles or a policy.
"""

import base64
import copy
import io
import time
from xml.etree import ElementTree as ET

import numpy as np

from .cloth_scene import ClothScene
from .flex_proximity import near_static_geometry
from .household_ik import rotation_error
from .material_robot_assets import panda_source
from .native_motion import NativeJointPlanner


class PandaClothScene(ClothScene):
    mode = "panda-cloth"
    solver = "Experimental Panda · frictional cloth shell"
    base_height = 0.4
    base_x, base_y = -0.1, -0.9
    finger_force_limit = 4.0

    def __init__(
        self,
        *,
        assets=None,
        pad_profile="source",
        contact_mode="passive",
        substep=0.0005,
        initial_joints=None,
    ):
        if pad_profile not in ("source", "experimental"):
            raise ValueError("Choose source or experimental pad contact parameters.")
        self.robot_assets, self.pad_profile = assets, pad_profile
        if contact_mode not in ("passive", "ipc"):
            raise ValueError("Choose passive or experimental IPC cloth contact.")
        self.contact_mode = contact_mode
        if substep not in (0.0005, 0.001):
            raise ValueError("Choose a qualified native integration step candidate.")
        self.integration_step = substep
        self.initial_joints = initial_joints
        super().__init__()
        from .panda_cloth_task import PandaClothTask

        self.task = PandaClothTask(self)

    def initialize(self, xml):
        root, source = ET.fromstring(xml), panda_source(self.robot_assets)
        root.find("option").set("timestep", str(self.integration_step))
        if self.contact_mode == "ipc":
            ET.SubElement(root.find("option"), "flag", ipc="enable")
        root.find("option").set("density", "1.225")
        root.find("option").set("viscosity", ".000018")
        ET.SubElement(root, "compiler", angle="radian")
        source.find(".//body[@name='robot0_base']").set(
            "pos", f"{self.base_x} {self.base_y} {self.base_height}"
        )
        for site in source.findall(".//site"):
            site.set("rgba", "0 0 0 0")
        for section in source:
            if section.tag == "compiler":
                continue
            destination = root.find(section.tag)
            if destination is None:
                destination = ET.SubElement(root, section.tag)
            for child in section:
                destination.append(copy.deepcopy(child))
        world = root.find("worldbody")
        ET.SubElement(
            world,
            "geom",
            name="robot_pedestal",
            type="box",
            pos=f"{self.base_x} {self.base_y} {self.base_height / 2}",
            size=f".15 .15 {self.base_height / 2}",
            rgba=".25 .28 .29 1",
        )
        for geom in list(world.findall("geom")):
            if geom.get("type") == "capsule":
                world.remove(geom)
        world.remove(world.find("body[@name='rail']"))
        root.find("actuator").remove(root.find("actuator/position[@joint='clamp_slide']"))
        worktop = world.find("geom[@name='worktop']")
        worktop.set("pos", "0 0 .80")
        worktop.set("size", ".55 .425 .02")
        cloth = world.find("flexcomp")
        cloth.set("pos", "0 -.38 .84")
        cloth.find("elasticity").set("damping", ".03")
        # Nearly inextensible edge constraints must also resist concentrated
        # fingertip loads. The rack profile's 4 ms compliance overstretched
        # during contact even when its settled frame looked plausible.
        cloth.find("edge").set("solref", "-100000000 -20000")
        # Isolated cloth drive, not calibrated Panda hardware. Motor control
        # regulates closure force instead of losing pressure as a thin towel
        # compresses and approaches the position servo's zero-gap target.
        for i in (1, 2):
            joint = root.find(f".//joint[@name='gripper0_finger_joint{i}']")
            joint.set("damping", "10")
            joint.set("frictionloss", ".1")
            joint.set("armature", ".01")
            motor = root.find(f"./actuator/position[@joint='gripper0_finger_joint{i}']")
            actuators = root.find("actuator")
            actuators.remove(motor)
            limit = f"{-self.finger_force_limit} {self.finger_force_limit}"
            ET.SubElement(
                actuators,
                "motor",
                name=motor.get("name"),
                joint=motor.get("joint"),
                ctrlrange=limit,
                ctrllimited="true",
                forcerange=limit,
                forcelimited="true",
            )
        if self.pad_profile == "experimental":
            for name in ("gripper0_finger1_pad_collision", "gripper0_finger2_pad_collision"):
                pad = root.find(f".//geom[@name='{name}']")
                # A declared exploration profile, not a physical calibration.
                # MuJoCo passive flex stiffness is internally mass-scaled;
                # solref/solimp here also govern ordinary rigid pad contacts.
                pad.set("priority", "2")
                pad.set("solref", "-2000000 -3000")
                pad.set("solimp", ".999 .999 .0001")
                pad.set("friction", "1 .01 .001")
        super().initialize(ET.tostring(root, encoding="unicode"))
        self.joints = [self.model.joint(f"robot0_joint{i}").id for i in range(1, 8)]
        self.qi = self.model.jnt_qposadr[self.joints]
        self.vi = self.model.jnt_dofadr[self.joints]
        self.motors = [self.model.actuator(f"robot0_torq_j{i}").id for i in range(1, 8)]
        self.site = self.model.site("gripper0_grip_site").id
        self.finger_motors = [
            self.model.actuator(f"gripper0_gripper_finger_joint{i}").id for i in (1, 2)
        ]
        self.finger_dofs = [self.model.joint(f"gripper0_finger_joint{i}").dofadr[0] for i in (1, 2)]
        self.pad_ids = {self.model.geom(f"gripper0_finger{i}_pad_collision").id for i in (1, 2)}
        self.robot_geoms = [
            g
            for g in range(self.model.ngeom)
            if self.model.geom(g).name.startswith(("robot0_", "gripper0_"))
            and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
        ]
        self.model.geom_group[self.robot_geoms] = 3
        self.data.joint("gripper0_finger_joint1").qpos[0] = 0.04
        self.data.joint("gripper0_finger_joint2").qpos[0] = -0.04
        self.finger_targets = np.array([0.04, -0.04])
        self.finger_force = np.zeros(2)
        self.closure_force = self.finger_force_limit
        self.finger_qpos = [
            self.model.joint(f"gripper0_finger_joint{i}").qposadr[0] for i in (1, 2)
        ]
        self.qdes = np.array([0, 0.19634954, 0, -2.61799388, 0, 2.94159265, 0.78539816])
        self.data.qpos[self.qi] = self.qdes
        self.vdes = np.zeros(7)
        self.kp = np.array([900, 900, 800, 800, 600, 400, 200])
        self.kv = np.array([90, 90, 80, 80, 50, 40, 25])
        self.peak_edge_strain = 0.0
        self.peak_strain_event = None
        self.mj.mj_forward(self.model, self.data)
        self.ik_data = copy.copy(self.data)
        self.jp, self.jr = np.zeros((3, self.model.nv)), np.zeros((3, self.model.nv))
        self.limits = self.model.jnt_range[self.joints]
        self.set_tilt(-30)
        self.checker = NativeJointPlanner(self.model, self.data, self.joints, self.robot_geoms)
        # Initialize the robot before the simulation clock starts; no task-time
        # object or robot pose changes are used by subsequent control.
        if self.initial_joints is None:
            self.qdes = self.clear_goal((-0.26, -0.49, 0.63))
        else:
            self.qdes = np.asarray(self.initial_joints, dtype=float).copy()
            if self.qdes.shape != (7,) or not self.checker.valid(self.qdes):
                raise ValueError("Choose seven collision-free initial Panda joint coordinates.")
        self.ready_joints = self.qdes.copy()
        self.data.qpos[self.qi] = self.qdes
        self.mj.mj_forward(self.model, self.data)
        self.camera.lookat[:] = [0, -0.4, 1]
        self.camera.distance = 2.5

    def set_tilt(self, degrees):
        angle = np.deg2rad(degrees)
        self.orientation = np.array(
            [[0, np.sin(angle), np.cos(angle)], [1, 0, 0], [0, np.cos(angle), -np.sin(angle)]]
        )

    def ik(self, position, seed):
        scratch = self.ik_data
        scratch.qpos[:] = self.data.qpos
        scratch.qpos[self.qi] = seed
        for _ in range(300):
            self.mj.mj_kinematics(self.model, scratch)
            self.mj.mj_comPos(self.model, scratch)
            ep = np.asarray(position) - scratch.site_xpos[self.site]
            er = rotation_error(self.orientation, scratch.site_xmat[self.site].reshape(3, 3))
            if np.linalg.norm(ep) < 0.0015 and np.linalg.norm(er) < 0.015:
                break
            self.mj.mj_jacSite(self.model, scratch, self.jp, self.jr, self.site)
            jacobian = np.r_[self.jp[:, self.vi], 0.25 * self.jr[:, self.vi]]
            delta = jacobian.T @ np.linalg.solve(
                jacobian @ jacobian.T + 0.0003 * np.eye(6), np.r_[ep, 0.25 * er]
            )
            scratch.qpos[self.qi] = np.clip(
                scratch.qpos[self.qi] + np.clip(delta, -0.1, 0.1),
                self.limits[:, 0] + 0.01,
                self.limits[:, 1] - 0.01,
            )
        return scratch.qpos[self.qi].copy(), float(np.linalg.norm(ep)), float(np.linalg.norm(er))

    def clear_goal(self, position):
        rng = np.random.default_rng(37)
        for attempt in range(61):
            seed = (
                self.data.qpos[self.qi]
                if attempt == 0
                else rng.uniform(self.limits[:, 0] + 0.1, self.limits[:, 1] - 0.1)
            )
            q, ep, er = self.ik(position, seed)
            if ep < 0.003 and er < 0.03 and self.checker.valid(q):
                return q
        raise ValueError("No native-collision-free Panda pose was found for this target.")

    def robot_step(self):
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
        if np.max(abs(self.finger_targets)) < 1e-8:
            requested_force = float(np.clip(self.closure_force, 0, self.finger_force_limit))
            finger_goal = np.array([-requested_force, requested_force])
        else:
            finger_goal = np.clip(
                500 * (self.finger_targets - self.data.qpos[self.finger_qpos])
                - 2 * self.data.qvel[self.finger_dofs],
                -self.finger_force_limit,
                self.finger_force_limit,
            )
        self.finger_force += np.clip(
            finger_goal - self.finger_force,
            -8 * self.model.opt.timestep,
            8 * self.model.opt.timestep,
        )
        self.data.ctrl[self.finger_motors] = self.finger_force
        self.mj.mj_step(self.model, self.data)
        points = self.data.flexvert_xpos
        lengths = np.linalg.norm(points[self.edges[:, 0]] - points[self.edges[:, 1]], axis=1)
        strain = lengths / self.lengths - 1
        candidate = float(np.max(abs(strain)))
        if candidate > self.peak_edge_strain:
            self.peak_edge_strain = candidate
            self.peak_strain_event = dict(
                time_s=float(self.data.time),
                phase=getattr(getattr(self, "task", None), "phase", None),
                lowest_point_m=float(points[:, 2].min()),
                mean_height_m=float(points[:, 2].mean()),
                tensile_strain=float(max(0, strain.max())),
                compressive_strain=float(max(0, -strain.min())),
            )

    def tick(self, n=1):
        for _ in range(n * self.substeps):
            self.robot_step()

    def advance(self, n):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native steps.")
        started = time.monotonic()
        before = float(self.data.time)
        for _ in range(n):
            if not self.task.step():
                break
        actual_ticks = (float(self.data.time) - before) / 0.01
        self.step_seconds = (time.monotonic() - started) / actual_ticks if actual_ticks > 0 else 0

    def command(self, value):
        if value == {"action": "detail"}:
            return self.detailed_snapshot()
        if set(value) == {"camera"}:
            if value["camera"] not in ("scene", "material"):
                raise ValueError("Choose the scene camera or material close-up.")
            self.camera_mode = value["camera"]
            if self.camera_mode == "scene":
                self.camera.lookat[:] = [0, -0.4, 1]
                self.camera.distance, self.camera.azimuth, self.camera.elevation = 2.5, -60, -22
            return self.frame()
        if value == {"action": "grip"}:
            self.task.start_grip()
        elif value == {"action": "release"}:
            self.task.start_release()
        elif value == {"action": "reset"}:
            self.mj.mj_resetData(self.model, self.data)
            self.qdes = self.ready_joints.copy()
            self.data.qpos[self.qi] = self.qdes
            self.data.joint("gripper0_finger_joint1").qpos[0] = 0.04
            self.data.joint("gripper0_finger_joint2").qpos[0] = -0.04
            self.finger_targets[:] = [0.04, -0.04]
            self.finger_force[:] = 0
            self.closure_force = self.finger_force_limit
            self.vdes[:], self.peak_edge_strain, self.step_seconds = 0, 0.0, 0.0
            self.peak_strain_event = None
            self.set_tilt(-30)
            self.task.reset()
            self.mj.mj_forward(self.model, self.data)
        elif set(value) == {"steps"}:
            self.advance(value["steps"])
        elif value != {"action": "frame"}:
            raise ValueError("Use the experimental Panda's native diagnostic controller.")
        return self.frame()

    def frame(self):
        from PIL import Image

        result = super().frame()
        result["grip"] = self.task.status()
        name = "robot0_eye_in_hand"
        self.renderer.update_scene(self.data, camera=name)
        stream = io.BytesIO()
        Image.fromarray(self.renderer.render()).save(stream, format="JPEG", quality=90)
        result["wrist"] = dict(
            image=base64.b64encode(stream.getvalue()).decode(),
            camera=name,
            body=self.model.body(int(self.model.cam_bodyid[self.model.camera(name).id])).name,
        )
        # Preserve the scene camera for detailed snapshot extraction.
        self.renderer.update_scene(self.data, camera=self.camera)
        return result

    def update_camera(self):
        # Inspect from the robot side of the counter. The material fixture's
        # rear view hid a low hem grasp behind the solid worktop.
        if self.camera_mode == "material":
            self.camera.lookat[:] = self.data.flexvert_xpos.mean(0)
            self.camera.distance, self.camera.azimuth, self.camera.elevation = 1.0, 125, -15
        else:
            self.camera.lookat[:] = [0, -0.6, 0.75]
            self.camera.distance, self.camera.azimuth, self.camera.elevation = 2.1, 125, -18

    def servo(self, position):
        q, ep, er = self.ik(position, self.qdes)
        self.checker.observe(self.data)
        delta = np.clip(q - self.qdes, -0.008, 0.008)
        hits = self.checker.contacts(self.qdes + delta) if ep < 0.004 and er < 0.04 else []
        self.last_servo = dict(position_error_m=ep, rotation_error_rad=er, contacts=hits[:3])
        if ep < 0.004 and er < 0.04 and not hits:
            self.vdes = delta / 0.01
            self.qdes += delta
        else:
            self.vdes[:] = 0
        self.tick()

    def contact_state(self):
        touched, surface_touched, supports, samples = set(), set(), set(), {}
        for contact in self.data.contact:
            if any(i >= 0 for i in contact.flex) and contact.dist < 0.0005:
                for geom in contact.geom:
                    if geom in self.pad_ids:
                        geom = int(geom)
                        surface_touched.add(geom)
                        rotation = self.data.geom_xmat[geom].reshape(3, 3)
                        local = rotation.T @ (contact.pos - self.data.geom_xpos[geom])
                        normal = rotation.T @ contact.frame[:3]
                        sign = (
                            1
                            if self.model.geom(geom).name == "gripper0_finger1_pad_collision"
                            else -1
                        )
                        inner = bool(abs(normal[1]) > 0.8 and sign * local[1] > 0.001)
                        if inner:
                            touched.add(geom)
                        sample = dict(
                            geom=self.model.geom(geom).name,
                            local_point_m=local.tolist(),
                            closing_normal_alignment=float(abs(normal[1])),
                            inner_face=inner,
                            penetration_m=float(contact.dist),
                            constraint_row=int(contact.efc_address),
                        )
                        if (
                            geom not in samples
                            or sample["closing_normal_alignment"]
                            > samples[geom]["closing_normal_alignment"]
                        ):
                            samples[geom] = sample
                    elif geom >= 0:
                        supports.add(self.model.geom(int(geom)).name)
        points = self.data.flexvert_xpos
        edge_bound = float(
            np.linalg.norm(points[self.edges[:, 0]] - points[self.edges[:, 1]], axis=1).max()
        )
        proximity = near_static_geometry(
            self.model,
            self.data,
            points,
            margin=float(self.model.flex_radius[0]) + 0.0005 + edge_bound,
        )
        return dict(
            opposing_pad_contacts=len(touched),
            pad_surface_contacts=len(surface_touched),
            pad_contact_samples=list(samples.values()),
            other_contact_surfaces=sorted(supports),
            external_supports=sorted(name for name in supports if not name.startswith("gripper0_")),
            near_static_surfaces=proximity,
            mean_height_m=float(self.data.flexvert_xpos[:, 2].mean()),
            min_height_m=float(self.data.flexvert_xpos[:, 2].min()),
            eef_position=self.data.site_xpos[self.site].tolist(),
            tracking_error_rad=float(np.max(abs(self.qdes - self.data.qpos[self.qi]))),
            finger_actuator_forces_n=self.data.actuator_force[self.finger_motors].tolist(),
            non_damping_passive_finger_load_n=(
                self.data.qfrc_passive[self.finger_dofs]
                + self.model.dof_damping[self.finger_dofs] * self.data.qvel[self.finger_dofs]
            ).tolist(),
        )

    def metrics(self):
        result = super().metrics()
        result.pop("fixture_position")
        result.pop("actuator_reference")
        result["native_step_peak_edge_strain"] = self.peak_edge_strain
        result["peak_strain_event"] = self.peak_strain_event
        result["finger_force_limit_n"] = self.finger_force_limit
        result["native_substep_s"] = float(self.model.opt.timestep)
        result["contact_mode"] = self.contact_mode
        result["robot_base_m"] = self.data.xpos[self.model.body("robot0_base").id].tolist()
        return result
