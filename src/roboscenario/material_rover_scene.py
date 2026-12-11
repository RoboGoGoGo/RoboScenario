"""Private full-detail rover composition with an exact resolved material room.

Native actuators move the robot. There are no object forces, grasps, recorded
episodes, wheel dynamics or claims of qualified material manipulation.
"""

import copy
import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def rover_source(folder=None):
    folder = Path(folder or ROOT / "runs/material-robots/rover-v1").resolve()
    config = json.loads((folder / "manifest.json").read_text())
    if (
        config.get("format") != "roboscenario-native-rover-v1"
        or config.get("source_version") != "1.5.2"
        or config.get("visual_decimation") is not False
    ):
        raise ValueError("Choose a full-detail native robosuite rover export")
    files = config["files_sha256"]
    if not {"rover.xml", "LICENSE.robosuite"}.issubset(files):
        raise ValueError("The rover source needs its model and license")
    for name, digest in files.items():
        path = (folder / name).resolve()
        if (
            not path.is_relative_to(folder)
            or not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("Rover source checksum mismatch: " + name)
    root = ET.parse(folder / "rover.xml").getroot()
    for asset in root.findall("./asset/*[@file]"):
        if asset.get("file") not in files:
            raise ValueError("Unverified rover model resource")
        asset.set("file", str(folder / asset.get("file")))
    return root, config


def compose_rover(scene, *, position=(-0.35, -2.3, 0), yaw=math.pi / 2, folder=None):
    """Retain room XML/resources while adding a namespaced native robot."""
    root = ET.fromstring(scene.xml)
    robot, recipe = rover_source(folder)
    compiler = root.find("compiler")
    degrees = compiler is None or compiler.get("angle", "degree") == "degree"
    # The checked rooms only override these global native geom defaults.
    # Canonical robot XML omits standard-valued fields, so isolate them from
    # those room defaults rather than inheriting different robot dynamics.
    defaults = root.find("default")
    if defaults is not None:
        for element in defaults:
            if element.tag != "geom" or set(element.attrib) - {"friction", "solref"}:
                raise ValueError("Qualify the rover against the changed room defaults")
    body = copy.deepcopy(robot.find("./worldbody/body[@name='robot0_base']"))
    body.set("pos", " ".join(map(str, position)))
    body.set("quat", f"{math.cos(yaw / 2)} 0 0 {math.sin(yaw / 2)}")
    for geom in body.iter("geom"):
        # Preserve physical contacts while hiding native debug collision
        # solids, as in the existing household rover viewer.
        if geom.get("group", "0") == "0":
            geom.set("group", "3")
        geom.attrib.setdefault("friction", ".5 .005 .0001")
        geom.attrib.setdefault("solref", ".02 1")
    if degrees:
        for joint in body.iter("joint"):
            if joint.get("type", "hinge") == "hinge":
                for key in ("range", "ref", "springref"):
                    if joint.get(key):
                        joint.set(
                            key,
                            " ".join(str(math.degrees(float(v))) for v in joint.get(key).split()),
                        )
    root.find("worldbody").append(body)
    for tag in ("asset", "actuator", "sensor", "contact", "equality", "tendon"):
        source = robot.find(tag)
        if source is None:
            continue
        destination = root.find(tag)
        if destination is None:
            destination = ET.SubElement(root, tag)
        existing = {element.get("name") for element in destination if element.get("name")}
        if existing & {element.get("name") for element in source if element.get("name")}:
            raise ValueError("Robot native names collide with room resources")
        destination.extend(copy.deepcopy(list(source)))
    return ET.tostring(root, encoding="unicode"), recipe


class MaterialRover:
    def __init__(self, scene, **placement):
        import mujoco

        if mujoco.__version__ != "4.1.0":
            raise ValueError("Material rover requires its isolated MuJoCo 4.1 worker")
        self.mj, self.scene = mujoco, scene
        self.xml, self.recipe = compose_rover(scene, **placement)
        self.model = mujoco.MjModel.from_xml_string(self.xml)
        self.data = mujoco.MjData(self.model)
        for name, value in self.recipe["initial_joint_positions"].items():
            joint = self.model.joint(name)
            self.data.qpos[int(joint.qposadr[0])] = value
        mujoco.mj_forward(self.model, self.data)
        self.arm = []
        for actuator in range(self.model.nu):
            name = self.model.actuator(actuator).name
            if name.startswith("robot0_torq_") or name == "mobilebase0_actuator_torso_height":
                joint = int(self.model.actuator_trnid[actuator, 0])
                q, dof = int(self.model.jnt_qposadr[joint]), int(self.model.jnt_dofadr[joint])
                self.arm.append((actuator, q, dof, float(self.data.qpos[q])))
        self.drive = [
            self.model.actuator("mobilebase0_actuator_mobile_" + axis).id
            for axis in ("forward", "side", "yaw")
        ]
        self.data.ctrl[self.model.actuator("gripper0_right_gripper_finger_joint1").id] = 0.04
        self.data.ctrl[self.model.actuator("gripper0_right_gripper_finger_joint2").id] = -0.04

    def step(self, drive=(0, 0, 0), *, steps=50):
        if (
            len(drive) != 3
            or not all(math.isfinite(v) and abs(v) <= 0.3 for v in drive)
            or type(steps) is not int
            or not 1 <= steps <= 1000
        ):
            raise ValueError("Choose bounded native rover velocities and substeps")
        # The source planar joints have authored Coulomb friction. Feed it
        # forward through their existing bounded actuators; a small velocity
        # command alone otherwise cannot overcome the 250 N / Nm breakaway.
        for actuator, velocity in zip(self.drive, drive):
            joint = int(self.model.actuator_trnid[actuator, 0])
            dof = int(self.model.jnt_dofadr[joint])
            gain = float(self.model.actuator_gainprm[actuator, 0])
            feedforward = np.sign(velocity) * self.model.dof_frictionloss[dof] / gain
            low, high = self.model.actuator_ctrlrange[actuator]
            self.data.ctrl[actuator] = np.clip(velocity + feedforward, low, high)
        for _ in range(steps):
            for actuator, q, dof, target in self.arm:
                torque = (
                    300 * (target - self.data.qpos[q])
                    - 35 * self.data.qvel[dof]
                    + self.data.qfrc_bias[dof]
                )
                low, high = self.model.actuator_ctrlrange[actuator]
                self.data.ctrl[actuator] = np.clip(torque, max(low, -1000), min(high, 1000))
            self.mj.mj_step(self.model, self.data)
        if self.data.xfrc_applied.any() or self.data.qfrc_applied.any():
            raise RuntimeError("Material rover forbids external object or joint assistance")
        if self.data.warning.number.any() or not np.isfinite(self.data.qpos).all():
            raise RuntimeError("Material rover encountered invalid native dynamics")
