"""Attach a prepared native flexible charging lead to the live room phone."""

import copy
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET


def add_phone_cable(root, folder=None):
    folder = Path(folder or Path(__file__).with_name("assets") / "room_detail/phone_cord")
    receipt = json.loads((folder / "manifest.json").read_text())
    data = (folder / "model.xml").read_bytes()
    if hashlib.sha256(data).hexdigest() != receipt["files"]["model.xml"]:
        raise ValueError("The native charging-lead model checksum changed.")
    phone = root.find(".//body[@name='bedroom-phone']")
    if phone is None:
        raise ValueError("A charging lead requires the live bedroom phone.")
    source = ET.fromstring(data)
    for tag in ("extension", "contact", "custom", "asset"):
        section = source.find(tag)
        if section is None:
            continue
        destination = root.find(tag)
        if destination is None:
            destination = ET.SubElement(root, tag)
        destination.extend(copy.deepcopy(list(section)))
    phone.extend(copy.deepcopy(list(source.find("worldbody/body"))))
    ET.SubElement(
        phone,
        "geom",
        name="phone_cord_strain_relief",
        type="capsule",
        fromto="0 -.071 .008 0 -.09 .008",
        size=".003",
        rgba=".035 .038 .043 1",
        mass="0",
        contype="0",
        conaffinity="0",
        group="1",
    )
