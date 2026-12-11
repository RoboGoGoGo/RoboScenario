"""Full source surfaces for the experimental lamp linkage.

Spring and wire skins are visual bindings, not qualified wire contact dynamics.
The spatial spring tendons live in the separate physical linkage model.
"""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .lamp_linkage import numbers

BONE_BODIES = {
    "def_root": "clamp",
    "def_pivot-holder": "clamp",
    "def_lamp-base-pivot": "base",
    "def_arm_1_a": "lower_a",
    "def_arm_1_b-c": "lower_b",
    "def_middle_pivot": "middle",
    "def_arm_2_a": "upper_a",
    "def_arm_2_b": "upper_b",
    "def_top_pivot": "top",
    "def_lamp_head_attach": "head_mount",
    "def_lamp_head": "shade",
    "def_lamp_button": "button",
    "def_lower-spring_bottom": "base",
    "def_lower-spring_top": "lower_b",
    "def_upper-spring_bottom": "middle",
    "def_upper-spring_top": "upper_b",
}


def load_binding(folder, part):
    folder = Path(folder).resolve()
    path = (folder / part["binding_file"]).resolve()
    if (
        not path.is_relative_to(folder)
        or hashlib.sha256(path.read_bytes()).hexdigest() != part["binding_sha256"]
    ):
        raise ValueError("Source lamp bindings changed.")
    with np.load(path, allow_pickle=False) as arrays:
        return {name: arrays[name].copy() for name in arrays.files}


def body_weights(folder, manifest, part, arrays):
    points = arrays["positions"]
    weights = {}
    name = part["mesh"]
    if name in ("geo_middle_wire.obj", "geo_top_wire.obj"):
        wire = next(
            w
            for w in manifest["wire_paths"]
            if w["name"] == name.removesuffix(".obj").replace("geo_", "cur_")
        )
        path = Path(folder) / wire["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != wire["sha256"]:
            raise ValueError("The original evaluated wire path changed.")
        with np.load(path, allow_pickle=False) as values:
            curve = values["positions"]
        lengths = np.linalg.norm(np.diff(curve, axis=0), axis=1)
        arc = np.r_[0, lengths.cumsum()]
        fractions = []
        for start in range(0, len(points), 1024):
            p = points[start : start + 1024, None, :]
            segments = np.diff(curve, axis=0)
            u = np.clip(np.sum((p - curve[:-1]) * segments, axis=2) / lengths**2, 0, 1)
            distance = np.linalg.norm(p - curve[:-1] - u[:, :, None] * segments, axis=2)
            index = np.argmin(distance, axis=1)
            fractions.extend(
                (arc[index] + u[np.arange(len(index)), index] * lengths[index]) / arc[-1]
            )
        fraction = np.asarray(fractions)
        first, second = (
            ("lower_a", "upper_a") if name == "geo_middle_wire.obj" else ("upper_a", "shade")
        )
        weights[first], weights[second] = 1 - fraction, fraction
    elif any(group.endswith("spring_middle") for group in part["groups"]):
        lower = "lower-spring" in name
        start = np.asarray(
            manifest["bones"]["def_lower-spring_bottom" if lower else "def_upper-spring_bottom"][
                "head"
            ]
        )
        end = np.asarray(
            manifest["bones"]["def_lower-spring_top" if lower else "def_upper-spring_top"]["head"]
        )
        delta = end - start
        fraction = np.clip((points - start) @ delta / (delta @ delta), 0, 1)
        first, second = ("base", "lower_b") if lower else ("middle", "upper_b")
        weights[first], weights[second] = 1 - fraction, fraction
    else:
        for i, group in enumerate(part["groups"]):
            if group not in BONE_BODIES:
                raise ValueError("Unmapped source lamp bone: " + group)
            body = BONE_BODIES[group]
            weights[body] = weights.get(body, np.zeros(len(points))) + arrays["weights"][:, i]
        remaining = 1 - sum(weights.values())
        if np.any(remaining < -1e-6):
            raise ValueError("Source corner weights exceed one.")
        weights["clamp"] = weights.get("clamp", np.zeros(len(points))) + np.maximum(remaining, 0)
    total = sum(weights.values())
    return {body: value / total for body, value in weights.items() if np.any(value > 0)}


def attach_lamp_source_surfaces(root, bodies, origins, manifest, folder):
    """Bind every source face, preserving UV seams and normal discontinuities."""
    folder = Path(folder)
    assets = root.find("asset")
    deformable = ET.SubElement(root, "deformable")
    maps = folder.parents[0] / "room-detail/desk_lamp_arm_01"
    raw = (maps / "manifest.json").read_bytes()
    surfaces = json.loads(raw)
    prefix = "detail_lamp_rig_" + hashlib.sha256(raw).hexdigest()[:12]
    for index in (0, 1):
        name = prefix + f"_visual_{index}"
        for key, default in (
            ("texture", f"part-{index:02d}-color.png"),
            ("normal_texture", f"part-{index:02d}-normal.png"),
            ("metallic_roughness_texture", f"part-{index:02d}-metallic-roughness.png"),
        ):
            path = maps / surfaces["parts"][index].get(key, default)
            if hashlib.sha256(path.read_bytes()).hexdigest() != surfaces["files"][path.name]:
                raise ValueError("The full source lamp material changed.")
        ET.SubElement(
            assets, "texture", name=name, type="2d", file=str(maps / f"part-{index:02d}-color.png")
        )
        ET.SubElement(
            assets,
            "material",
            name=name,
            texture=name,
            rgba="1 1 1 1",
            specular=".2",
            shininess=".2",
        )
    components = []
    for part in manifest["parts"]:
        arrays = load_binding(folder, part)
        weights = body_weights(folder, manifest, part, arrays)
        components.append((arrays, weights))
        names = list(weights)
        dense = np.column_stack([weights[name] for name in names])
        corner_data = np.column_stack(
            (arrays["positions"], arrays["texcoords"], arrays["normals"], dense)
        )
        for material in np.unique(arrays["material_ids"]):
            faces = arrays["faces"][arrays["material_ids"] == material]
            compact, inverse = np.unique(corner_data[faces.ravel()], axis=0, return_inverse=True)
            uv = compact[:, 3:5].copy()
            # Match MuJoCo's direct OBJ importer, which flips source V.
            uv[:, 1] = 1 - uv[:, 1]
            skin = ET.SubElement(
                deformable,
                "skin",
                name=Path(part["mesh"]).stem + f"_{material}",
                material=prefix + f"_visual_{material}",
                vertex=numbers(compact[:, :3]),
                texcoord=numbers(uv),
                face=" ".join(map(str, inverse)),
                rgba="1 1 1 1",
                group="1",
                inflate="0",
            )
            for i, name in enumerate(names):
                selected = np.flatnonzero(compact[:, 8 + i] > 0)
                if not len(selected):
                    continue
                ET.SubElement(
                    skin,
                    "bone",
                    body=name,
                    bindpos=numbers(origins[name]),
                    bindquat="1 0 0 0",
                    vertid=" ".join(map(str, selected)),
                    vertweight=numbers(compact[selected, 8 + i]),
                )
    # Authored 550 g total mass, distributed by declared component weights.
    # Each component uses a uniform surface-mass approximation of full geometry.
    declared = {name: float(body.find("inertial").get("mass")) for name, body in bodies.items()}
    scale = 0.55 / sum(declared.values())
    for name, body in bodies.items():
        area_sum, first, second = 0.0, np.zeros(3), np.zeros((3, 3))
        for arrays, weights in components:
            if name not in weights:
                continue
            triangles = arrays["positions"][arrays["faces"]]
            area = (
                np.linalg.norm(
                    np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
                    axis=1,
                )
                / 2
            )
            area *= weights[name][arrays["faces"]].mean(1)
            summed = triangles.sum(1)
            moment = (
                np.einsum("ni,nj->nij", summed, summed)
                + np.einsum("nki,nkj->nij", triangles, triangles)
            ) / 12
            area_sum += float(area.sum())
            first += (area[:, None] * triangles.mean(1)).sum(0)
            second += (area[:, None, None] * moment).sum(0)
        if area_sum <= 0:
            raise ValueError("A moving lamp component has no source surface mass: " + name)
        center = first / area_sum
        covariance = second / area_sum - np.outer(center, center)
        mass = declared[name] * scale
        inertia = mass * (np.trace(covariance) * np.eye(3) - covariance)
        if np.linalg.eigvalsh(inertia).min() <= 0:
            raise ValueError("Source surface inertia must be positive definite.")
        inertial = body.find("inertial")
        inertial.attrib.clear()
        inertial.attrib.update(
            pos=numbers(center - origins[name]),
            mass=str(mass),
            fullinertia=numbers(
                [
                    inertia[0, 0],
                    inertia[1, 1],
                    inertia[2, 2],
                    inertia[0, 1],
                    inertia[0, 2],
                    inertia[1, 2],
                ]
            ),
        )
    return root
