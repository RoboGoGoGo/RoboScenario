"""Instantiate prepared articulated storage while retaining every source visual.

Linkage dimensions come from source object origins. Masses, joint damping and
friction are authored assumptions. Prepared contacts require independent native
checks before a room profile can publish this asset.
"""

import hashlib
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .scene_bundle import verify_manifest


def numbers(values):
    return " ".join(format(float(v), ".17g") for v in np.asarray(values).ravel())


def attach_storage(
    root,
    slug,
    *,
    name,
    position=(0, 0, 0),
    yaw=0.0,
    scale=1.0,
    view="storage",
    folder=None,
    contact_clearance=0.0,
):
    if not 0.25 <= scale <= 2.0:
        raise ValueError("Storage scale must remain between 0.25 and 2")
    if not math.isfinite(contact_clearance) or not 0 <= contact_clearance <= 0.003:
        raise ValueError("Candidate contact clearance must be between zero and three millimetres")
    if folder is None:
        raise ValueError(
            "Select a prepared candidate folder explicitly; storage assets are not released"
        )
    folder = Path(folder)
    manifest = verify_manifest(folder)
    if manifest.get("format") != "roboscenario-storage-mechanism-v1":
        raise ValueError("Prepare the source storage linkage first")
    if root.find(f".//body[@name='{name}']") is not None:
        raise ValueError("Storage body is already present: " + name)
    assets = root.find("asset")
    if assets is None:
        assets = ET.SubElement(root, "asset")
    world = root.find("worldbody")
    compiler = root.find("compiler")
    degrees = compiler is None or compiler.get("angle", "degree") == "degree"
    angle_scale = 180 / math.pi if degrees else 1.0
    prefix = (
        "detail_"
        + name.replace("-", "_")
        + "_"
        + hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()[:12]
    )
    body = ET.SubElement(
        world,
        "body",
        name=name,
        pos=numbers(position),
        quat=numbers([math.cos(math.radians(yaw) / 2), 0, 0, math.sin(math.radians(yaw) / 2)]),
    )
    parts = {part["mesh"]: (index, part) for index, part in enumerate(manifest["parts"])}
    fixtures = [
        dict(id=name, name=slug.replace("_", " ").title(), view=view, joint=None, body=name)
    ]
    for link in manifest["links"]:
        index, part = parts[link["part"]]
        joint = link["joint"]
        pivot = np.asarray(link["pivot_m"]) * scale if joint else np.zeros(3)
        key = name + "-" + link["id"]
        parent = ET.SubElement(body, "body", name=key, pos=numbers(pivot)) if joint else body
        if joint:
            interval = np.asarray(joint["range"]) * (
                scale if joint["type"] == "slide" else angle_scale
            )
            ref = joint["ref"] * (scale if joint["type"] == "slide" else angle_scale)
            ET.SubElement(
                parent,
                "joint",
                name=key + "_joint",
                type=joint["type"],
                axis=numbers(joint["axis"]),
                range=numbers(interval),
                ref=str(ref),
                damping=str(joint["damping"]),
                frictionloss=str(joint["frictionloss"]),
                armature=".005",
            )
            bounds = np.asarray(link["bounds_m"]) * scale
            center = bounds.mean(0) - pivot
            half = (bounds[1] - bounds[0]) / 2
            mass = joint["mass_kg"] * scale**3
            inertia = (
                mass
                / 3
                * np.array(
                    [
                        half[1] ** 2 + half[2] ** 2,
                        half[0] ** 2 + half[2] ** 2,
                        half[0] ** 2 + half[1] ** 2,
                    ]
                )
            )
            ET.SubElement(
                parent,
                "inertial",
                pos=numbers(center),
                mass=str(mass),
                diaginertia=numbers(inertia),
            )
        else:
            # Even the fixed carcass needs a valid inertial frame in native
            # runtimes that compute articulated subtree centres of mass.
            bounds = np.asarray(link["bounds_m"]) * scale
            half = (bounds[1] - bounds[0]) / 2
            mass = 25.0 * scale**3  # Authored cabinet mass; not measured.
            ET.SubElement(
                parent,
                "inertial",
                pos=numbers(bounds.mean(0)),
                mass=str(mass),
                diaginertia=numbers(mass / 3 * (np.sum(half**2) - half**2)),
            )
        visual = prefix + f"_visual_{index}"
        ET.SubElement(
            assets,
            "mesh",
            name=visual,
            file=str((folder / part["mesh"]).resolve()),
            scale=numbers([scale] * 3),
        )
        material = dict(name=visual, rgba="1 1 1 1", specular=".1", shininess=".08")
        if part.get("texture"):
            ET.SubElement(
                assets,
                "texture",
                name=visual,
                type="2d",
                file=str((folder / part["texture"]).resolve()),
            )
            material["texture"] = visual
        ET.SubElement(assets, "material", **material)
        ET.SubElement(
            parent,
            "geom",
            name=visual,
            type="mesh",
            mesh=visual,
            material=visual,
            pos=numbers(-pivot),
            group="1",
            contype="0",
            conaffinity="0",
            mass="0",
        )
        nearest = None
        target = np.asarray(link["handle_point_m"]) * scale
        contact_scale = np.ones(3)
        contact_offset = -pivot
        if joint and contact_clearance:
            # Source game assets have flush, sometimes intersecting furniture
            # panels. Author a running gap in moving contacts only. The visual,
            # joint pivot/reference and mass are unchanged. This is a candidate
            # proxy approximation, not measured manufacturing calibration.
            bounds = np.asarray(link["bounds_m"]) * scale
            span = bounds[1] - bounds[0]
            if np.any(span <= 2 * contact_clearance):
                raise ValueError("Running clearance exceeds a moving link dimension")
            contact_scale -= 2 * contact_clearance / span
            contact_offset = bounds.mean(0) * (1 - contact_scale) - pivot
        for i, filename in enumerate(link["collision_meshes"]):
            contact = prefix + f"_{link['id']}_contact_{i}"
            ET.SubElement(
                assets,
                "mesh",
                name=contact,
                file=str((folder / filename).resolve()),
                scale=numbers(scale * contact_scale),
            )
            ET.SubElement(
                parent,
                "geom",
                name=contact,
                type="mesh",
                mesh=contact,
                pos=numbers(contact_offset),
                group="3",
                rgba="0 0 0 0",
                mass="0",
                friction=".65 .01 .001",
                # Fixed wood contacts must retain their declared stiffness
                # when touching an object with MuJoCo's softer default geom.
                priority="1",
                solref=".003 1",
                solimp=".995 .999 .0001",
            )
            # The site is the actual source surface point. A geom name is retained
            # for legacy inspection; robot bindings should use handle_site.
            if nearest is None:
                nearest = contact
        if joint:
            site = key + "_handle_site"
            ET.SubElement(
                parent, "site", name=site, pos=numbers(target - pivot), size=".005", rgba="0 0 0 0"
            )
            label = link["id"].replace("-", " ")
            fixtures.append(
                dict(
                    id=key,
                    name=slug.replace("_", " ").title() + " · " + label,
                    view=view,
                    joint=key + "_joint",
                    body=key,
                    handle=nearest,
                    handle_site=site,
                    source_link=link["source_node"],
                    operation="slide" if joint["type"] == "slide" else "hinge",
                    native_robot_qualified=False,
                    candidate_contact_clearance_m=contact_clearance,
                )
            )
    return fixtures


def standalone(slug, *, folder=None, contact_clearance=0.0):
    root = ET.fromstring("""<mujoco model="Full-source storage mechanism candidate">
      <compiler angle="radian"/><option timestep=".001" integrator="implicitfast" iterations="100" tolerance="1e-9"/>
      <visual><global offwidth="1024" offheight="768"/></visual>
      <asset/><worldbody><light pos="0 -2 3"/><geom name="floor" type="plane" size="3 3 .1" rgba=".45 .43 .4 1"/></worldbody>
    </mujoco>""")
    fixtures = attach_storage(
        root, slug, name="storage", folder=folder, contact_clearance=contact_clearance
    )
    return ET.tostring(root, encoding="unicode"), fixtures
