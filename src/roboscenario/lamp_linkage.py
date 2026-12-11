"""Experimental source-pivot lamp linkage, separate from qualified room assets.

This authors two native closed four-bars, head joints, a spring-loaded button
and spatial spring tendons. Masses, springs and friction are uncalibrated. The
linkage builder alone does not qualify collision geometry or wire dynamics.
"""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np


def numbers(values):
    return " ".join(format(float(v), ".17g") for v in np.asarray(values).ravel())


def source_lamp_linkage(folder=None):
    folder = Path(
        folder
        or Path(__file__).resolve().parents[2]
        / "runs/asset-candidates/desk-lamp-native-bindings-v1"
    )
    manifest = json.loads((folder / "manifest.json").read_text())
    if (
        manifest.get("format") != "roboscenario-native-lamp-bindings-v1"
        or manifest.get("geometry_decimated") is not False
    ):
        raise ValueError("Prepare the complete source lamp bindings first.")
    bones = manifest["bones"]

    def point(name):
        return np.asarray(bones[name]["head"], dtype=float)

    axis = np.asarray(bones["def_arm_1_b-c"]["matrix"], dtype=float)[:3, 0]
    axis /= np.linalg.norm(axis)
    root = ET.fromstring("""<mujoco model="Source lamp linkage candidate">
      <compiler angle="radian"/><option timestep=".0005" integrator="implicitfast" iterations="100" tolerance="1e-10"/>
      <default><joint damping=".08" armature=".00001" frictionloss=".005" limited="true" range="-1 1" solreflimit=".002 1" solimplimit=".995 .999 .00001"/>
      <site size=".002" rgba="0 0 0 0"/></default>
      <asset/><worldbody/><equality/><tendon/><actuator/>
    </mujoco>""")
    world, equality, actuators = (
        root.find("worldbody"),
        root.find("equality"),
        root.find("actuator"),
    )
    bodies, origins = {}, {}

    def body(name, parent, origin, mass, *, joint_axis=None, joint_range="-1 1", slide=False):
        origins[name] = np.asarray(origin)
        container = world if parent is None else bodies[parent]
        relative = origin if parent is None else origin - origins[parent]
        node = ET.SubElement(container, "body", name=name, pos=numbers(relative))
        bodies[name] = node
        if joint_axis is not None:
            ET.SubElement(
                node,
                "joint",
                name=name,
                type="slide" if slide else "hinge",
                axis=numbers(joint_axis),
                range=joint_range,
            )
        ET.SubElement(
            node,
            "inertial",
            pos="0 0 0",
            mass=str(mass),
            diaginertia=numbers(np.full(3, mass * 0.005)),
        )
        return node

    body("clamp", None, np.zeros(3), 0.04)
    body(
        "base",
        "clamp",
        point("def_lamp-base-pivot"),
        0.05,
        joint_axis=[0, 0, 1],
        joint_range="-1.57 1.57",
    )
    body("lower_a", "base", point("def_arm_1_a"), 0.04, joint_axis=axis, joint_range="-.6 .6")
    body("lower_b", "base", point("def_arm_1_b-c"), 0.06, joint_axis=axis, joint_range="-.6 .6")
    body("middle", "lower_a", point("def_middle_pivot"), 0.03, joint_axis=axis)
    body("upper_a", "middle", point("def_arm_2_a"), 0.035, joint_axis=axis, joint_range="-.6 .6")
    body("upper_b", "middle", point("def_arm_2_b"), 0.035, joint_axis=axis, joint_range="-.6 .6")
    body("top", "upper_a", point("def_top_pivot"), 0.025, joint_axis=axis)
    body(
        "head_mount",
        "top",
        point("ctrl_top_rotation_B"),
        0.025,
        joint_axis=np.asarray(bones["ctrl_top_rotation_B"]["matrix"])[:3, 2],
        joint_range="-.5 .5",
    )
    body(
        "shade",
        "head_mount",
        point("def_lamp_head"),
        0.16,
        joint_axis=np.asarray(bones["ctrl_top_rotation_A"]["matrix"])[:3, 1],
        joint_range="-.5 .5",
    )
    button = body(
        "button",
        "shade",
        point("def_lamp_button"),
        0.001,
        joint_axis=np.asarray(bones["def_lamp_button"]["matrix"])[:3, 1],
        joint_range="-.006103 0",
        slide=True,
    )
    button.find("joint").set("stiffness", "180")
    button.find("joint").set("damping", ".06")
    button.find("joint").set("frictionloss", "0")
    button.find("joint").set("armature", ".000001")
    button.find("joint").set("solreflimit", ".001 1")
    for first, second, anchor in (
        ("lower_b", "middle", point("def_arm_2_b")),
        ("upper_b", "top", point("ctrl_top_rotation_B")),
    ):
        ET.SubElement(
            equality,
            "connect",
            name=first + "_pin",
            body1=first,
            body2=second,
            anchor=numbers(anchor - origins[first]),
            solref=".004 1",
            solimp=".95 .995 .0001",
        )
    for name, first, second, start, end, stiffness, rest in (
        ("lower", "base", "lower_b", "def_lower-spring_bottom", "def_lower-spring_top", 300, 0.12),
        (
            "upper",
            "middle",
            "upper_b",
            "def_upper-spring_bottom",
            "def_upper-spring_top",
            150,
            0.12,
        ),
    ):
        for side, offset in (("a", -0.012), ("b", 0.012)):
            sites = []
            for suffix, parent, bone in (("start", first, start), ("end", second, end)):
                site = f"{name}_{side}_{suffix}"
                ET.SubElement(
                    bodies[parent],
                    "site",
                    name=site,
                    pos=numbers(point(bone) + offset * axis - origins[parent]),
                )
                sites.append(site)
            tendon = ET.SubElement(
                root.find("tendon"),
                "spatial",
                name=f"{name}_{side}",
                stiffness=str(stiffness),
                damping=".4",
                springlength=str(rest),
                width=".001",
            )
            for site in sites:
                ET.SubElement(tendon, "site", site=site)
    for name, kp, cap in (
        ("base", 30, 2),
        ("lower_b", 60, 4),
        ("upper_b", 40, 4),
        ("head_mount", 8, 0.6),
        ("shade", 8, 0.6),
    ):
        ET.SubElement(
            actuators,
            "position",
            name=name,
            joint=name,
            kp=str(kp),
            kv="2",
            ctrllimited="true",
            ctrlrange="-.5 .5",
            forcelimited="true",
            forcerange=f"{-cap} {cap}",
        )
    ET.SubElement(
        actuators,
        "motor",
        name="button",
        joint="button",
        ctrllimited="true",
        ctrlrange="-1.5 0",
        forcelimited="true",
        forcerange="-1.5 0",
    )
    return root, bodies, origins, manifest
