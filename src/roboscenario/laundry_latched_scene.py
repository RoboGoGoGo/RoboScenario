"""Exact current laundry assets with additional native appliance lock constraints."""

import copy
import hashlib
from xml.etree import ElementTree as ET

from . import laundry_current
from .appliance_latch import install_door_latch


def resolve_latched_room(*, release=None):
    parent = laundry_current.resolve_room(release=release)
    scene = copy.copy(parent)
    for field in ("xml", "portable_xml"):
        root = ET.fromstring(getattr(parent, field))
        for name in ("washer", "dryer"):
            install_door_latch(root, name=name + "_door_lock", door_joint=name + "_hinge")
        setattr(scene, field, ET.tostring(root, encoding="unicode"))
    scene.profile = {**copy.deepcopy(parent.profile), "native_door_latches": ["washer", "dryer"]}
    scene.provenance = {
        **copy.deepcopy(parent.provenance),
        "parent_scene_sha256": parent.lock()["scene_sha256"],
        "door_latch_scope": "Authored native equality locks; release after disabled drive and twenty stable native stop steps. No detailed bolt mechanism or calibrated break load.",
    }
    scene.definitions = copy.deepcopy(parent.definitions)
    environment = scene.definitions[0]["data"]["native"]
    environment["model_sha256"] = hashlib.sha256(scene.portable_xml.encode()).hexdigest()
    environment["profile"] = copy.deepcopy(scene.profile)
    return scene
