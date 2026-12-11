"""Explicit experimental repair of the robosuite 1.5.2 2F-140 linkage.

Signed 1:1 mimic relations follow ros-industrial/robotiq at
45196f6558fe8ba9d89bc8a105396c68c3e7e892. The native tendon names do not
identify left/right consistently, so match joint names and signed axes.
The two distal pin pairs are connected members of each closed linkage.
Geometry, masses, inertias, pad contact parameters and actuators stay intact.
"""

import copy
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

REFERENCE_COMMIT = "45196f6558fe8ba9d89bc8a105396c68c3e7e892"


def reference_robotiq140_pad_path(model, data, *, prefix="gripper0_"):
    """Read-only native FK of pad gaps and midpoint motion during closure.

    These are kinematic planning inputs, not a force-controlled grasp result.
    The mechanism must already have the checked signed 1:1 relationships.
    """
    import mujoco

    scratch = copy.copy(data)
    joint_names = (
        "finger_joint",
        "left_inner_finger_joint",
        "left_inner_knuckle_joint",
        "right_outer_knuckle_joint",
        "right_inner_finger_joint",
        "right_inner_knuckle_joint",
    )
    joints = [model.joint(prefix + name).qposadr[0] for name in joint_names]
    pads = [model.geom(prefix + side + "_fingerpad_collision").id for side in ("left", "right")]
    site = model.site(prefix + "grip_site").id
    angles = np.linspace(0, 0.65, 131)
    gaps, offsets = [], []
    for angle in angles:
        scratch.qpos[joints] = angle * np.array([1, 1, -1, -1, 1, -1])
        mujoco.mj_kinematics(model, scratch)
        closing = scratch.geom_xpos[pads[1]] - scratch.geom_xpos[pads[0]]
        distance = np.linalg.norm(closing)
        closing /= distance
        half_widths = sum(
            abs(scratch.geom_xmat[p].reshape(3, 3).T @ closing) @ model.geom_size[p] for p in pads
        )
        gaps.append(distance - half_widths)
        offsets.append(
            scratch.site_xmat[site].reshape(3, 3).T
            @ (scratch.geom_xpos[pads].mean(0) - scratch.site_xpos[site])
        )
    if not np.all(np.diff(gaps) < 0):
        raise ValueError("The checked reference pads must close monotonically.")
    return angles, np.asarray(gaps), np.asarray(offsets)


def reference_robotiq140_mechanism(root, *, prefix="gripper0_"):
    relations = (
        ("finger_joint", "left_inner_finger_joint", 1.5, -1.0),
        ("right_outer_knuckle_joint", "right_inner_finger_joint", -1.5, 1.0),
        ("left_inner_finger_joint", "left_inner_knuckle_joint", 3.5, 1.0),
        ("right_inner_finger_joint", "right_inner_knuckle_joint", 3.5, 1.0),
    )
    for name in (
        "finger_joint",
        "left_inner_finger_joint",
        "left_inner_knuckle_joint",
        "right_outer_knuckle_joint",
        "right_inner_finger_joint",
        "right_inner_knuckle_joint",
    ):
        joint = root.find(f".//joint[@name='{prefix + name}']")
        axis = [-1, 0, 0] if name == "finger_joint" else [1, 0, 0]
        if joint is None or not np.array_equal(np.fromstring(joint.get("axis", ""), sep=" "), axis):
            raise ValueError("The reference repair requires the checked native 2F-140 joint axes.")
    for first, second, original, corrected in relations:
        matches = []
        for tendon in root.findall("tendon/fixed"):
            joints = tendon.findall("joint")
            if [j.get("joint") for j in joints] == [prefix + first, prefix + second]:
                matches.append(joints)
        if len(matches) != 1:
            raise ValueError("The reference repair requires the original 2F-140 tendon pairs.")
        a, b = matches[0]
        if float(a.get("coef", "0")) != 1 or float(b.get("coef", "0")) not in (original, corrected):
            raise ValueError("The 2F-140 coupling differs from the checked source profile.")
        b.set("coef", str(corrected))
    contact = root.find("contact")
    if contact is None:
        contact = ET.SubElement(root, "contact")
    existing = {frozenset((e.get("body1"), e.get("body2"))) for e in contact.findall("exclude")}
    for side in ("left", "right"):
        bodies = (prefix + side + "_inner_knuckle", prefix + side + "_inner_finger")
        if frozenset(bodies) not in existing:
            ET.SubElement(contact, "exclude", body1=bodies[0], body2=bodies[1])
    return root


def detailed_robotiq140_knuckle_contacts(root, folder, *, prefix="gripper0_"):
    """Opt-in convex parts of original visuals; retain every world contact mask."""
    folder = Path(folder).resolve()
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest.get("format") != "roboscenario-robotiq140-knuckle-contacts-v1":
        raise ValueError("Choose the prepared full-source knuckle contacts.")
    if sorted(p.get("part", "") for p in manifest.get("parts", [])) != [
        "inner_knuckle",
        "outer_knuckle",
    ]:
        raise ValueError("The contact candidate must contain both original knuckle parts.")
    assets = root.find("asset")
    for part in manifest["parts"]:
        name = part["part"]
        if name not in ("outer_knuckle", "inner_knuckle") or part["visual_decimation"] is not False:
            raise ValueError("Unrecognized native knuckle geometry.")
        if not part.get("hulls"):
            raise ValueError("Native knuckle contacts cannot be empty.")
        source = root.find(f"asset/mesh[@name='{prefix}robotiq_arg2f_140_{name}_vis']")
        if (
            hashlib.sha256(Path(source.get("file")).read_bytes()).hexdigest()
            != part["source_sha256"]
        ):
            raise ValueError("The native knuckle source differs from this contact candidate.")
        hulls = []
        for index, item in enumerate(part["hulls"]):
            path = (folder / item["file"]).resolve()
            if (
                not path.is_relative_to(folder)
                or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]
            ):
                raise ValueError("Native knuckle contact checksum mismatch.")
            mesh = f"{prefix}detailed_{name}_{index}"
            ET.SubElement(assets, "mesh", name=mesh, file=str(path))
            hulls.append(mesh)
        for side in ("left", "right"):
            body = root.find(f".//body[@name='{prefix}{side}_{name}']")
            old = body.find(f"geom[@name='{prefix}{side}_{name}_collision']")
            visual = body.find(f"geom[@name='{prefix}{side}_{name}_visual']")
            for index, mesh in enumerate(hulls):
                geom = copy.deepcopy(old)
                geom.set("name", f"{prefix}{side}_{name}_contact_{index}")
                geom.set("mesh", mesh)
                geom.set("mass", "0")
                for attribute in ("pos", "quat"):
                    if visual.get(attribute) is None:
                        geom.attrib.pop(attribute, None)
                    else:
                        geom.set(attribute, visual.get(attribute))
                body.append(geom)
            # Original simplified contact mesh remains available for inspection.
            old.set("contype", "0")
            old.set("conaffinity", "0")
    return root
