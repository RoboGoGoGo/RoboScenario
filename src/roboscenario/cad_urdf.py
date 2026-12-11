"""Export checked CAD links to URDF with explicit full-surface contacts."""

import math
from pathlib import Path
from xml.etree import ElementTree as ET

from .cad_contacts import read_asset


def numbers(values):
    return " ".join(format(float(value), ".17g") for value in values)


def source_mesh_urdf(folder, *, efforts, speeds):
    """Retain every visual triangle; actuator limits belong to the caller.

    Source-surface contact is a different contact representation from the
    checked MuJoCo pieces and requires independent backend qualification.
    """
    folder = Path(folder).resolve()
    asset = read_asset(folder)
    root = ET.Element("robot", name=asset["asset"])
    parts = {part["name"]: part for part in asset["parts"]}
    for name, material in asset["materials"].items():
        ET.SubElement(
            ET.SubElement(root, "material", name=name), "color", rgba=numbers(material["rgba"])
        )
    for link in asset["links"]:
        element = ET.SubElement(root, "link", name=link["name"])
        inertial = ET.SubElement(element, "inertial")
        ET.SubElement(inertial, "origin", xyz=numbers(link["center_of_mass_m"]), rpy="0 0 0")
        ET.SubElement(inertial, "mass", value=str(link["mass_kg"]))
        inertia = link["inertia_kg_m2"]
        ET.SubElement(
            inertial,
            "inertia",
            **{
                "i" + a + b: str(inertia[i][j])
                for a, b, i, j in (
                    ("x", "x", 0, 0),
                    ("x", "y", 0, 1),
                    ("x", "z", 0, 2),
                    ("y", "y", 1, 1),
                    ("y", "z", 1, 2),
                    ("z", "z", 2, 2),
                )
            },
        )
        for name in link["parts"]:
            part = parts[name]
            mesh = (folder / part["mesh"]).resolve()
            if not mesh.is_relative_to(folder):
                raise ValueError("CAD meshes must stay inside their verified asset folder")
            for tag in ("visual", "collision"):
                shape = ET.SubElement(element, tag, name=name)
                ET.SubElement(shape, "origin", xyz="0 0 0", rpy="0 0 0")
                ET.SubElement(
                    ET.SubElement(shape, "geometry"), "mesh", filename=str(mesh), scale="1 1 1"
                )
                if tag == "visual":
                    ET.SubElement(shape, "material", name=part["material"])
        if link["parent"] is None:
            continue
        spec = link["joint"]
        if spec["type"] not in ("hinge", "slide"):
            raise ValueError("URDF export requires declared hinge or slide CAD links")
        key = link["name"]
        effort, speed = efforts[key], speeds[key]
        if not all(math.isfinite(v) and v > 0 for v in (effort, speed)):
            raise ValueError("Declare positive finite CAD joint effort and speed limits")
        joint = ET.SubElement(
            root,
            "joint",
            name=key + "_joint",
            type="revolute" if spec["type"] == "hinge" else "prismatic",
        )
        ET.SubElement(joint, "parent", link=link["parent"])
        ET.SubElement(joint, "child", link=key)
        ET.SubElement(joint, "origin", xyz=numbers(link["position_m"]), rpy="0 0 0")
        ET.SubElement(joint, "axis", xyz=numbers(spec["axis"]))
        ET.SubElement(
            joint,
            "limit",
            lower=str(spec["range"][0]),
            upper=str(spec["range"][1]),
            effort=str(effort),
            velocity=str(speed),
        )
        ET.SubElement(
            joint,
            "dynamics",
            damping=str(spec.get("damping", 0)),
            friction=str(spec.get("frictionloss", 0)),
        )
    return ET.tostring(root, encoding="unicode"), asset
