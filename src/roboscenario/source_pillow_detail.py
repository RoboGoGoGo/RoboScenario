"""Complete source pillow visuals with bounded native convex-volume contacts.

Independent from the retained experimental SDF contact profile. Only explicit
live-room callers opt into this profile; original task XML stays unchanged.
"""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

PILLOWS = (("sofa-cushion-sage", "throw_pillow_01"), ("sofa-cushion-clay", "throw_pillow_02"))


def candidate_asset_root():
    return (
        Path(__file__).resolve().parents[2] / "runs/asset-candidates/room-pillows-convex-volume-v1"
    )


def numbers(values):
    return " ".join(format(float(value), ".17g") for value in np.asarray(values).ravel())


def source_pillow_profile_available():
    runs = candidate_asset_root().parents[1]
    try:
        for relative in (
            "source-pillows-convex-geometry-v1/qualification.json",
            "source-pillows-room-convex331-v2/qualification.json",
            "source-pillows-room-convex337-v1/qualification.json",
        ):
            receipt = json.loads((runs / relative).read_text())
            if receipt.get("passed") is not True:
                return False
            for _, slug in PILLOWS:
                if (
                    hashlib.sha256(
                        (candidate_asset_root() / slug / "manifest.json").read_bytes()
                    ).hexdigest()
                    != receipt["asset_manifest_sha256"][slug]
                ):
                    return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def source_pillow_rover_profile_available():
    if not source_pillow_profile_available():
        return False
    try:
        receipt = json.loads(
            (
                candidate_asset_root().parents[1]
                / "source-pillows-scanned-rover-contact-v1/qualification.json"
            ).read_text()
        )
        return (
            receipt.get("passed") is True
            and set(receipt["results"]) == {"toy-car", "toy-train", "robot-toy"}
            and all(
                r.get("passed") is True and r.get("exact_initial_state_match") is True
                for r in receipt["results"].values()
            )
            and all(
                hashlib.sha256(
                    (candidate_asset_root() / slug / "manifest.json").read_bytes()
                ).hexdigest()
                == receipt["asset_manifest_sha256"][slug]
                for _, slug in PILLOWS
            )
        )
    except (OSError, ValueError, KeyError):
        return False


def import_source_pillows(root, *, asset_root=None):
    assets = root.find("asset")
    for body_name, slug in PILLOWS:
        folder = Path(asset_root or candidate_asset_root()) / slug
        raw = (folder / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        if (
            manifest.get("collision_type") != "convex-volume-clusters"
            or manifest.get("all_repaired_tetrahedra_retained") is not True
            or manifest["maximum_face_upper_bound_m"] > 0.004
        ):
            raise ValueError("Prepare the bounded source pillow contacts first.")
        for name, expected in manifest["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("Source pillow asset identity changed: " + name)
        body = root.find(f".//body[@name='{body_name}']")
        if body is None or body.find("body") is not None:
            raise ValueError("The source pillow requires its own existing movable body.")
        inertial = body.find("inertial")
        mass = (
            float(inertial.get("mass"))
            if inertial is not None
            else sum(float(g.get("mass", "0")) for g in body.findall("geom"))
        )
        if mass <= 0:
            raise ValueError("Preserve the pillow's positive declared mass.")
        for child in list(body):
            if child.tag in ("geom", "inertial"):
                body.remove(child)
        inertia = np.asarray(manifest["inertia_per_kg_m2"]) * mass
        ET.SubElement(
            body,
            "inertial",
            mass=str(mass),
            pos=numbers(manifest["center_of_mass_m"]),
            fullinertia=numbers(inertia[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]]),
        )
        prefix = (
            "detail_" + body_name.replace("-", "_") + "_" + hashlib.sha256(raw).hexdigest()[:12]
        )
        visual = prefix + "_visual_0"
        ET.SubElement(assets, "mesh", name=visual, file=str(folder / "model.obj"))
        ET.SubElement(assets, "texture", name=visual, type="2d", file=str(folder / "texture.png"))
        ET.SubElement(
            assets, "material", name=visual, texture=visual, specular=".08", shininess=".05"
        )
        ET.SubElement(
            body,
            "geom",
            name=visual,
            type="mesh",
            mesh=visual,
            material=visual,
            contype="0",
            conaffinity="0",
            mass="0",
            group="1",
        )
        for i, filename in enumerate(manifest["collision_meshes"]):
            name = prefix + f"_contact_{i}"
            ET.SubElement(assets, "mesh", name=name, file=str(folder / filename))
            ET.SubElement(
                body,
                "geom",
                name=name,
                type="mesh",
                mesh=name,
                mass="0",
                group="3",
                rgba="0 0 0 0",
                condim="6",
                friction=".7 .015 .002",
                solref=".025 1",
                solimp=".85 .95 .002",
                priority="1",
            )
        if root.find(".//body[@name='sofa']") is not None and body_name == "sofa-cushion-clay":
            point = np.fromstring(body.get("pos"), sep=" ")
            point[1] += 0.20
            body.set("pos", numbers(point))
            body.attrib.pop("euler", None)
            body.set("quat", "0 0 0 1")
    return root
