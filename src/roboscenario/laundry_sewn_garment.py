"""Private sewn-garment composition in the exact current furnished laundry."""

import copy
import hashlib
from xml.etree import ElementTree as ET

import numpy as np

from . import laundry_current
from .sewn_garment import numbers, read_garment
from .sewn_garment_scene import RUNTIME, checked_runtime


def compose_laundry_garment():
    checked_runtime()
    mesh, asset = read_garment()
    scene = laundry_current.resolve_room()
    root = ET.fromstring(scene.xml)
    source = ET.parse(RUNTIME / "model.xml").getroot()
    # Canonical garment nodes omit standard-valued joint fields. They may not
    # inherit different passive dynamics from a room's default class.
    defaults = root.find("default")
    if defaults is not None and any(child.tag != "geom" for child in defaults):
        raise ValueError("Qualify garment composition against the changed room defaults")
    if root.find(".//body[@name='cotton-tee']") is not None:
        raise ValueError("The room already contains this garment")
    body = copy.deepcopy(source.find("./worldbody/body[@name='cotton-tee']"))
    # Start above a clear patch of the same room floor. All original garments,
    # furniture and their authored placements remain in the model.
    placement = np.array([0.0, -0.30, 0.12])
    body.set("pos", numbers(placement))
    root.find("worldbody").append(body)
    for tag in ("asset", "deformable", "equality"):
        incoming = source.find(tag)
        if incoming is None:
            continue
        target = root.find(tag)
        if target is None:
            target = ET.SubElement(root, tag)
        existing = {node.get("name") for node in target if node.get("name")}
        if existing & {node.get("name") for node in incoming if node.get("name")}:
            raise ValueError("Garment native names overlap furnished-room resources")
        target.extend(copy.deepcopy(list(incoming)))
    xml = ET.tostring(root, encoding="unicode")
    return (
        xml,
        scene,
        mesh,
        dict(
            source_room_sha256=scene.lock()["scene_sha256"],
            native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
            garment_mass_kg=asset["mass_kg"],
            garment_initial_position_m=placement.tolist(),
            existing_room_assets_replaced=False,
            room_handling_qualified=False,
            robot_grasp_qualified=False,
            current_room_promoted=False,
            recording=False,
            generated_episodes=0,
        ),
    )
