"""Native moving clock hands using the original source meshes and pivots.

Hands advance with simulation time through small velocity actuators. Drive and
inertia parameters are authored approximations, not a measured clock mechanism.
"""

import math
from xml.etree import ElementTree as ET

HANDS = {
    "second_hand": ("seconds", 60),
    "minute_hand": ("minutes", 3600),
    "houd_hand": ("hours", 43200),
}
HAND_MASS = 0.0001


def add_clock_hands(root, body, prefix, manifest):
    actuators = root.find("actuator")
    if actuators is None:
        actuators = ET.SubElement(root, "actuator")
    for index, part in enumerate(manifest["parts"]):
        if part.get("source_node") not in HANDS:
            continue
        name, _ = HANDS[part["source_node"]]
        pivot = part["source_node_origin_m"]
        child = ET.SubElement(
            body, "body", name="bedside_clock_" + name, pos=" ".join(map(str, pivot))
        )
        ET.SubElement(
            child,
            "inertial",
            mass=str(HAND_MASS),
            pos="0 0 0",
            diaginertia=".00000002 .00000003 .00000002",
        )
        joint = "bedside_clock_" + name + "_joint"
        ET.SubElement(
            child,
            "joint",
            name=joint,
            type="hinge",
            axis="0 1 0",
            limited="false",
            damping="0",
            frictionloss="0",
            armature=".00000001",
        )
        visual = body.find(f"geom[@name='{prefix}_visual_{index}']")
        if visual is None:
            raise ValueError("The source clock hand mesh is missing.")
        body.remove(visual)
        visual.set("pos", " ".join(str(-x) for x in pivot))
        child.append(visual)
        ET.SubElement(
            actuators,
            "velocity",
            name="bedside_clock_" + name + "_drive",
            joint=joint,
            kv=".001",
            forcelimited="true",
            forcerange="-.0001 .0001",
        )


def start_clock(model, data):
    names = {model.actuator(i).name: i for i in range(model.nu)}
    for name, period in HANDS.values():
        key = "bedside_clock_" + name + "_drive"
        if key in names:
            data.ctrl[names[key]] = 2 * math.pi / period


def clock_state(model, data):
    hands = {}
    for name, _ in HANDS.values():
        joint = model.joint("bedside_clock_" + name + "_joint")
        motor = model.actuator("bedside_clock_" + name + "_drive")
        hands[name] = dict(
            angle_rad=float(data.qpos[joint.qposadr[0]]),
            angular_velocity_rad_s=float(data.qvel[joint.dofadr[0]]),
            drive_torque_nm=float(data.actuator_force[motor.id]),
        )
    return dict(simulation_time_s=float(data.time), hands=hands)
