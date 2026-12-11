"""Import checked CAD link exports without a CAD kernel in the simulator runtime."""

import hashlib
import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .scene_bundle import compile_native_scene, verify_manifest


def numbers(values):
    return " ".join(format(float(v), ".17g") for v in np.asarray(values).ravel())


def read_asset(folder):
    folder = Path(folder)
    asset = verify_manifest(folder)
    if asset.get("format") != "roboscenario-cad-assembly-v1" or asset.get("units") != "m":
        raise ValueError("CAD assembly exports require the SI assembly format")
    parts = {p["name"]: p for p in asset["parts"]}
    if len(parts) != len(asset["parts"]):
        raise ValueError("CAD part names must be unique")
    names = set()
    used = []
    roots = []
    references = set(asset["cad_sources"])
    for part in parts.values():
        references.update((part["mesh"], part["cad_file"]))
        if part["material"] not in asset["materials"]:
            raise ValueError("CAD part material is missing")
    for material in asset["materials"].values():
        if material.get("texture"):
            references.add(material["texture"])
    if references - asset["files"].keys():
        raise ValueError("CAD sources and visuals must be hash inventoried")
    for link in asset["links"]:
        name = link["name"]
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name)
            or name in names
        ):
            raise ValueError("CAD links require unique native names")
        if link["parent"] is None:
            roots.append(name)
        elif link["parent"] not in names:
            raise ValueError("CAD parents must precede their children")
        names.add(name)
        used.extend(link["parts"])
        mass = link["mass_kg"]
        center = np.asarray(link["center_of_mass_m"])
        inertia = np.asarray(link["inertia_kg_m2"])
        if (
            not np.isfinite(mass)
            or mass <= 0
            or center.shape != (3,)
            or not np.isfinite(center).all()
            or inertia.shape != (3, 3)
            or not np.isfinite(inertia).all()
            or not np.allclose(inertia, inertia.T, atol=1e-12)
        ):
            raise ValueError("CAD mass, centre of mass and inertia are invalid")
        eigen = np.linalg.eigvalsh(inertia)
        if eigen[0] <= 0 or eigen[2] > eigen[:2].sum() + 1e-10:
            raise ValueError("CAD inertia must be physically realizable")
        joint = link["joint"]
        if joint:
            axis = np.asarray(joint["axis"])
            interval = np.asarray(joint["range"])
            if (
                joint["type"] not in ("slide", "hinge")
                or axis.shape != (3,)
                or not np.isfinite(axis).all()
                or not np.isclose(np.linalg.norm(axis), 1)
                or interval.shape != (2,)
                or not np.isfinite(interval).all()
                or interval[0] >= interval[1]
            ):
                raise ValueError("CAD joint axes, types and limits are invalid")
            if any(
                not math.isfinite(joint[k]) or joint[k] < 0
                for k in ["damping", "frictionloss", "armature"]
            ):
                raise ValueError("CAD joint dynamics must be finite and nonnegative")
    if len(roots) != 1 or set(used) != parts.keys() or len(used) != len(set(used)):
        raise ValueError("CAD assembly needs one root and one owner per part")
    return asset


def attach_assembly(root, folder, *, name=None, position=(0, 0, 0), yaw=0.0, scale=1.0):
    if not math.isfinite(scale) or not 0.25 <= scale <= 2:
        raise ValueError("Choose a CAD scale between 0.25 and 2")
    folder = Path(folder)
    asset = read_asset(folder)
    root_name = asset["links"][0]["name"]
    name = name or root_name
    if (
        not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name)
        or root.find(f".//body[@name='{name}']") is not None
    ):
        raise ValueError("CAD assembly instance name is invalid or already present")

    def renamed(value):
        return name + value[len(root_name) :] if value.startswith(root_name) else name + "-" + value

    prefix = (
        "cad_"
        + name
        + "_"
        + hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()[:12]
    )
    resources = root.find("asset")
    if resources is None:
        resources = ET.SubElement(root, "asset")
    world = root.find("worldbody")
    bodies = {}
    parts = {p["name"]: p for p in asset["parts"]}
    fixtures = []
    compiler = root.find("compiler")
    degrees = compiler is None or compiler.get("angle", "degree") == "degree"
    for key, material in asset["materials"].items():
        attributes = dict(
            name=prefix + "_" + key,
            rgba=numbers(material["rgba"]),
            specular=str(material["specular"]),
            shininess=str(material["shininess"]),
        )
        if material.get("texture"):
            ET.SubElement(
                resources,
                "texture",
                name=prefix + "_" + key,
                type="2d",
                file=str((folder / material["texture"]).resolve()),
            )
            attributes["texture"] = prefix + "_" + key
        ET.SubElement(resources, "material", **attributes)
    for link in asset["links"]:
        key = renamed(link["name"])
        parent = world if link["parent"] is None else bodies[link["parent"]]
        pos = np.asarray(link["position_m"]) * scale
        if link["parent"] is None:
            pos += np.asarray(position)
        body = ET.SubElement(parent, "body", name=key, pos=numbers(pos))
        bodies[link["name"]] = body
        if link["parent"] is None:
            body.set(
                "quat",
                numbers([math.cos(math.radians(yaw) / 2), 0, 0, math.sin(math.radians(yaw) / 2)]),
            )
        matrix = np.asarray(link["inertia_kg_m2"]) * scale**5
        ET.SubElement(
            body,
            "inertial",
            pos=numbers(np.asarray(link["center_of_mass_m"]) * scale),
            mass=str(link["mass_kg"] * scale**3),
            fullinertia=numbers(
                [matrix[0, 0], matrix[1, 1], matrix[2, 2], matrix[0, 1], matrix[0, 2], matrix[1, 2]]
            ),
        )
        joint = link["joint"]
        if joint:
            factor = scale if joint["type"] == "slide" else 180 / math.pi if degrees else 1.0
            ET.SubElement(
                body,
                "joint",
                name=key + "_joint",
                type=joint["type"],
                axis=numbers(joint["axis"]),
                range=numbers(np.asarray(joint["range"]) * factor),
                damping=str(joint["damping"]),
                frictionloss=str(joint["frictionloss"]),
                armature=str(joint["armature"]),
            )
        handle = None
        for part_name in link["parts"]:
            part = parts[part_name]
            mesh = prefix + "_" + part_name
            ET.SubElement(
                resources,
                "mesh",
                name=mesh,
                file=str((folder / part["mesh"]).resolve()),
                scale=numbers([scale] * 3),
            )
            ET.SubElement(
                body,
                "geom",
                name=mesh + "_visual",
                type="mesh",
                mesh=mesh,
                material=prefix + "_" + part["material"],
                mass="0",
                contype="0",
                conaffinity="0",
                group="1",
            )
            for i, shape in enumerate(part["collision"]):
                attrs = dict(
                    name=mesh + f"_contact_{i}",
                    type=shape["type"],
                    pos=numbers(np.asarray(shape["pos_m"]) * scale),
                    mass="0",
                    group="3",
                    rgba="0 0 0 0",
                    friction=".65 .01 .001",
                    solref=".004 1",
                    solimp=".99 .999 .0005",
                )
                if shape["type"] == "box":
                    attrs["size"] = numbers(np.asarray(shape["half_size_m"]) * scale)
                elif shape["type"] == "cylinder":
                    attrs["size"] = numbers(
                        [shape["radius_m"] * scale, shape["half_length_m"] * scale]
                    )
                    attrs["zaxis"] = numbers(shape["axis"])
                else:
                    raise ValueError("Unsupported authored CAD contact primitive")
                ET.SubElement(body, "geom", **attrs)
                if part_name.endswith("-handle"):
                    handle = attrs["name"]
                    ET.SubElement(
                        body,
                        "site",
                        name=key + "_handle_site",
                        pos=attrs["pos"],
                        size=".005",
                        rgba="0 0 0 0",
                    )
        fixtures.append(
            dict(
                id=key,
                name=key.replace("-", " ").title(),
                view="dresser",
                body=key,
                joint=key + "_joint" if joint else None,
                handle=handle,
                physical_scope="CAD solid mass properties; authored density and guide dynamics",
            )
        )
    return fixtures


def resolve_asset(folder):
    folder = Path(folder).resolve()
    asset = read_asset(folder)
    root = ET.fromstring(
        """<mujoco model="CAD assembly"><compiler angle="radian"/><option timestep=".002" integrator="implicitfast" iterations="100"/><visual><global offwidth="1024" offheight="768"/></visual><asset/><worldbody><light pos="0 -2 3"/><geom name="floor" type="box" pos="0 0 -.05" size="2 2 .05" rgba=".5 .5 .48 1"/></worldbody></mujoco>"""
    )
    attach_assembly(root, folder)
    manifest_sha = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    source = dict(
        asset=asset["asset"],
        source="Parametric CAD",
        license=asset["license"],
        manifest_sha256=manifest_sha,
        visual_triangles=sum(p["faces"] for p in asset["parts"]),
        geometry_decimated=False,
        file_resources={
            n: "resources/" + s + Path(n).suffix.lower() for n, s in asset["files"].items()
        },
    )
    return compile_native_scene(
        ET.tostring(root, encoding="unicode"),
        identity="roboscenario/cad/" + asset["asset"],
        name="CAD dresser assembly",
        profile=dict(room="asset-inspection", asset=asset["asset"], authoring="CAD"),
        provenance=dict(
            cad_authoring=asset["authoring"], physical_scope=asset["physics_scope"], recording=False
        ),
        asset_info={asset["links"][0]["name"]: dict(source=source, license=asset["license"])},
        extra_resources=[folder / "manifest.json", *(folder / n for n in asset["files"])],
    )
