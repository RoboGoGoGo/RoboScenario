"""Full CAD visuals with explicit primitives and selected full-surface contacts.

This declares a different contact representation from the full-mesh URDF.
It never decimates or changes a visual mesh, inertial tensor or joint frame.
Each consuming backend still needs its own physical qualification.
"""

import math
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from .cad_urdf import numbers, source_mesh_urdf


def contact_rotation(shape):
    if "quat" in shape:
        return Rotation.from_quat(shape["quat"], scalar_first=True)
    if shape["type"] == "cylinder":
        axis = np.asarray(shape["axis"], dtype=float)
        if (
            axis.shape != (3,)
            or not np.isfinite(axis).all()
            or not np.isclose(np.linalg.norm(axis), 1)
        ):
            raise ValueError("CAD cylinder contacts require a unit axis")
        # Rotate local Z to the declared axis, including the antiparallel case.
        quaternion = np.array([1 + axis[2], -axis[1], axis[0], 0.0])
        if np.linalg.norm(quaternion) < 1e-10:
            quaternion = np.array([0, 1, 0, 0])
        return Rotation.from_quat(quaternion / np.linalg.norm(quaternion), scalar_first=True)
    return Rotation.identity()


def contact_rpy(shape):
    """Canonical URDF XYZ angles; a right-angle pitch has a nonunique yaw."""
    matrix = contact_rotation(shape).as_matrix()
    horizontal = math.hypot(matrix[0, 0], matrix[1, 0])
    pitch = math.atan2(-matrix[2, 0], horizontal)
    if horizontal > 1e-10:
        return (
            math.atan2(matrix[2, 1], matrix[2, 2]),
            pitch,
            math.atan2(matrix[1, 0], matrix[0, 0]),
        )
    return (math.atan2(-matrix[1, 2], matrix[1, 1]), pitch, 0.0)


def cad_contact_urdf(folder, *, efforts, speeds, full_surface_parts=()):
    xml, asset = source_mesh_urdf(folder, efforts=efforts, speeds=speeds)
    root = ET.fromstring(xml)
    parts = {p["name"]: p for p in asset["parts"]}
    full = set(full_surface_parts)
    if full - parts.keys():
        raise ValueError("Choose existing CAD parts for full-surface contact")
    primitive_count = 0
    for link in asset["links"]:
        element = root.find("link[@name='" + link["name"] + "']")
        for old in list(element.findall("collision")):
            if old.get("name") not in full:
                element.remove(old)
        for name in link["parts"]:
            if name in full:
                continue
            for index, shape in enumerate(parts[name]["collision"]):
                position = np.asarray(shape["pos_m"], dtype=float)
                if position.shape != (3,) or not np.isfinite(position).all():
                    raise ValueError("CAD contact positions must be finite")
                collision = ET.SubElement(
                    element, "collision", name=name + "_contact_" + str(index)
                )
                ET.SubElement(
                    collision,
                    "origin",
                    xyz=numbers(position),
                    rpy=numbers(contact_rpy(shape)),
                )
                geometry = ET.SubElement(collision, "geometry")
                if shape["type"] == "box":
                    dimensions = np.asarray(shape["half_size_m"], float) * 2
                    if (
                        dimensions.shape != (3,)
                        or not np.isfinite(dimensions).all()
                        or not (dimensions > 0).all()
                    ):
                        raise ValueError("CAD boxes need positive finite dimensions")
                    ET.SubElement(geometry, "box", size=numbers(dimensions))
                elif shape["type"] == "cylinder":
                    radius, length = float(shape["radius_m"]), 2 * float(shape["half_length_m"])
                    if not np.isfinite([radius, length]).all() or min(radius, length) <= 0:
                        raise ValueError("CAD cylinders need positive finite dimensions")
                    ET.SubElement(geometry, "cylinder", radius=str(radius), length=str(length))
                else:
                    raise ValueError("Qualify the new CAD primitive type before URDF export")
                primitive_count += 1
    recipe = dict(
        source_visual_triangles=sum(p["faces"] for p in asset["parts"]),
        visual_meshes_unchanged=True,
        full_surface_parts=sorted(full),
        full_surface_triangles=sum(parts[name]["faces"] for name in full),
        explicit_cad_primitives=primitive_count,
        contact_policy="Full CAD source surfaces for selected parts, explicit authored CAD primitives for other parts",
        source_folder=str(Path(folder).resolve()),
        native_backend_qualified=False,
    )
    return ET.tostring(root, encoding="unicode"), asset, recipe
