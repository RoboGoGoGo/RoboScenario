"""Native door-lock constraint and explicit drum-stop interlock."""

from xml.etree import ElementTree as ET


def install_door_latch(root, *, name, door_joint):
    joint = root.find(".//joint[@name='" + door_joint + "']")
    if joint is None:
        raise ValueError("A native latch requires an existing appliance door hinge")
    equalities = root.find("equality")
    if equalities is None:
        equalities = ET.SubElement(root, "equality")
    if equalities.find("*[@name='" + name + "']") is not None:
        raise ValueError("Native door latch already exists")
    ET.SubElement(
        equalities,
        "joint",
        name=name,
        joint1=door_joint,
        polycoef="0 0 0 0 0",
        active="false",
        solref=".002 1",
        solimp=".999 .9999 .0001",
    )


class DoorLatch:
    def __init__(self, model, data, *, name, door_joint, drum_joint):
        import mujoco

        self.model, self.data = model, data
        self.equality = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_EQUALITY, name)
        if self.equality < 0:
            raise ValueError("Missing native door-lock constraint")
        self.door_q = int(model.joint(door_joint).qposadr[0])
        self.door_dof = int(model.joint(door_joint).dofadr[0])
        self.drum_dof = int(model.joint(drum_joint).dofadr[0])
        self.drive_enabled = False
        self.stopped_steps = 0

    def observe_step(self):
        self.stopped_steps = (
            self.stopped_steps + 1 if abs(self.data.qvel[self.drum_dof]) < 0.01 else 0
        )

    def request_drive(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Choose a native drum drive state")
        if enabled:
            if (
                abs(self.data.qpos[self.door_q]) >= 0.015
                or abs(self.data.qvel[self.door_dof]) >= 0.02
            ):
                raise ValueError("Close and settle the appliance door before spinning the drum")
            self.data.eq_active[self.equality] = True
        self.drive_enabled = enabled
        self.stopped_steps = 0

    def release(self):
        if (
            self.drive_enabled
            or self.stopped_steps < 20
            or abs(self.data.qvel[self.drum_dof]) >= 0.01
        ):
            raise ValueError("Stop the drum and wait for stable rest before unlocking the door")
        self.data.eq_active[self.equality] = False

    @property
    def engaged(self):
        return bool(self.data.eq_active[self.equality])
