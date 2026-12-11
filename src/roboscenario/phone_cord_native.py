"""Private MuJoCo 4.1 charging-lead migration using native elastic rods.

Keeps the existing detailed connector and clamped phone attachment. Its ideal
two-point connector joint permits axial rotation; connector torsion and material
calibration are not inherited from the retired plugin model.
"""

import copy
import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET


def merge_pinned_mass(inertial, positions, point_mass):
    """Merge translational rod-node mass into an explicit body inertia."""
    import numpy as np

    if any(key in inertial.attrib for key in ("euler", "axisangle", "xyaxes", "zaxis")):
        raise ValueError("Pinned wire needs a declared inertia frame")
    quat = np.array(list(map(float, inertial.get("quat", "1 0 0 0").split())))
    if not np.allclose(abs(quat), [1, 0, 0, 0], atol=1e-14, rtol=0):
        raise ValueError("Pinned wire needs a body-aligned explicit inertia")
    mass = float(inertial.get("mass"))
    center = np.array(list(map(float, inertial.get("pos").split())))
    if "fullinertia" in inertial.attrib:
        xx, yy, zz, xy, xz, yz = map(float, inertial.get("fullinertia").split())
        tensor = np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]])
    else:
        tensor = np.diag(list(map(float, inertial.get("diaginertia").split())))
    positions = np.asarray(positions, dtype=float)
    total = mass + len(positions) * point_mass
    merged = (mass * center + point_mass * positions.sum(0)) / total

    def shift(delta):
        return (delta @ delta) * np.eye(3) - np.outer(delta, delta)

    tensor += mass * shift(center - merged)
    for position in positions:
        tensor += point_mass * shift(position - merged)
    inertial.attrib.pop("diaginertia", None)
    inertial.attrib.pop("quat", None)
    inertial.set("mass", str(total))
    inertial.set("pos", " ".join(map(str, merged)))
    inertial.set(
        "fullinertia",
        " ".join(map(str, [*tensor.diagonal(), tensor[0, 1], tensor[0, 2], tensor[1, 2]])),
    )


def migrate_phone_cord(root):
    folder = Path(__file__).with_name("assets") / "room_detail/phone_cord"
    receipt = json.loads((folder / "manifest.json").read_text())
    if not (
        hashlib.sha256((folder / "model.xml").read_bytes()).hexdigest()
        == receipt["files"]["model.xml"]
    ):
        raise ValueError("The source charging-lead checksum changed")
    phone = root.find("./worldbody/body[@name='bedroom-phone']")
    if phone is None:
        raise ValueError("The cable migration requires the checked phone assembly")
    old = phone.find("body[@name='phone_cord_B_first']")
    if old is None:
        raise ValueError("The phone rod migration requires the checked original cable")
    last = old.find(".//body[@name='phone_cord_B_last']")
    connector_geoms = [
        copy.deepcopy(element)
        for element in last.findall("geom")
        if element.get("name", "").startswith("phone_cord_usb_")
    ]
    if len(connector_geoms) < 4:
        raise ValueError("Keep the detailed native connector in the rod migration")
    phone.remove(old)
    for section_name in ("extension", "contact", "custom"):
        section = root.find(section_name)
        if section is None:
            continue
        for element in list(section):
            if (
                element.get("plugin") == "mujoco.elasticity.cable"
                or element.get("name", "").startswith("composite_phone_cord_")
                or any(
                    element.get(key, "").startswith("phone_cord_B") for key in ("body1", "body2")
                )
            ):
                section.remove(element)
        if not len(section):
            root.remove(section)
    length, radius, segments = receipt["length_m"], receipt["radius_m"], receipt["segments"]
    spacing = length / segments
    mass = 1100 * math.pi * radius**2 * length
    # Flexcomp omits pinned point bodies. Their mass belongs to the parent
    # phone, including its center of mass and parallel-axis inertia.
    pinned_mass = mass / (segments + 1)
    inertial = phone.find("inertial")
    if inertial is None:
        raise ValueError("Pinned wire needs the checked explicit phone inertia")
    merge_pinned_mass(inertial, [[0, -0.09, 0.008], [spacing, -0.09, 0.008]], pinned_mass)
    flex = ET.SubElement(
        phone,
        "flexcomp",
        name="phone_cord",
        type="grid",
        dim="1",
        count=f"{segments + 1} 1 1",
        spacing=f"{spacing} {spacing} {spacing}",
        pos=f"{length / 2} -.09 .008",
        radius=str(radius),
        mass=str(mass),
        rgba=".035 .038 .043 1",
    )
    ET.SubElement(
        flex, "edge", equality="true", solref="-100000000 -20000", solimp=".9999 .9999 .0001"
    )
    ET.SubElement(
        flex,
        "elasticity",
        young=str(receipt["bend_pa"]),
        shear=str(receipt["twist_pa"]),
        damping=".002",
    )
    ET.SubElement(flex, "contact", selfcollide="auto", friction=".7 .005 .001", solref=".004 1")
    ET.SubElement(flex, "pin", id="0 1")
    connector = ET.SubElement(
        phone, "body", name="phone_cord_usb", pos=f"{length - spacing} -.09 .008"
    )
    for axis in range(3):
        vector = [0, 0, 0]
        vector[axis] = 1
        ET.SubElement(
            connector,
            "joint",
            name="phone_cord_usb_slide_" + str(axis),
            type="slide",
            axis=" ".join(map(str, vector)),
            limited="false",
            damping="0",
        )
    ET.SubElement(connector, "joint", name="phone_cord_usb_rotation", type="ball", damping=".0001")
    connector.extend(connector_geoms)
    equality = root.find("equality")
    if equality is None:
        equality = ET.SubElement(root, "equality")
    contacts = root.find("contact")
    if contacts is None:
        contacts = ET.SubElement(root, "contact")
    for index in (segments - 1, segments):
        ET.SubElement(
            equality,
            "connect",
            name="phone_cord_usb_attachment_" + str(index),
            body1="phone_cord_" + str(index),
            body2="phone_cord_usb",
            anchor="0 0 0",
            solref=".004 1",
            solimp=".9999 .9999 .0001",
        )
        ET.SubElement(contacts, "exclude", body1="phone_cord_usb", body2="phone_cord_" + str(index))
    return dict(
        native_backend="mujoco-4.1.0",
        model="Native discrete elastic rod",
        source_manifest_sha256=hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
        length_m=length,
        radius_m=radius,
        segments=segments,
        wire_mass_kg=mass,
        pinned_wire_mass_kg=2 * pinned_mass,
        connector_geometry_preserved=True,
        first_edge_clamped_to_phone=True,
        connector_axial_rotation_free=True,
        constitutive_parameters_calibrated=False,
    )
