"""CAD contacts with explicit local orientations, retaining legacy export parity."""

import copy
import hashlib
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from . import cad_assembly
from .scene_bundle import compile_native_scene

CONTRACT = "roboscenario-oriented-contacts-v1"


def read_asset(folder):
    asset = cad_assembly.read_asset(folder)
    for part in asset["parts"]:
        for shape in part["collision"]:
            if "quat" not in shape:
                continue
            quat = np.asarray(shape["quat"], dtype=float)
            if (
                asset.get("contact_contract") != CONTRACT
                or shape["type"] != "box"
                or quat.shape != (4,)
                or not np.isfinite(quat).all()
                or not np.isclose(np.linalg.norm(quat), 1, atol=1e-10)
            ):
                raise ValueError("Oriented CAD contacts need an explicit unit-quaternion contract")
    return asset


def orient(root, folder, name):
    asset = read_asset(folder)
    prefix = (
        "cad_"
        + name
        + "_"
        + hashlib.sha256((Path(folder) / "manifest.json").read_bytes()).hexdigest()[:12]
    )
    for part in asset["parts"]:
        for index, shape in enumerate(part["collision"]):
            if "quat" in shape:
                geom = root.find(
                    ".//geom[@name='" + prefix + "_" + part["name"] + f"_contact_{index}']"
                )
                if geom is None:
                    raise ValueError("Oriented CAD contact was not attached")
                geom.set("quat", cad_assembly.numbers(shape["quat"]))


def attach_assembly(root, folder, **kwargs):
    asset = read_asset(folder)
    fixtures = cad_assembly.attach_assembly(root, folder, **kwargs)
    orient(root, folder, kwargs.get("name") or asset["links"][0]["name"])
    return fixtures


def resolve_asset(folder):
    asset = read_asset(folder)
    base = cad_assembly.resolve_asset(folder)
    if not any("quat" in shape for part in asset["parts"] for shape in part["collision"]):
        return base
    root = ET.fromstring(base.xml)
    orient(root, folder, asset["links"][0]["name"])
    provenance = copy.deepcopy(base.provenance)
    provenance["contact_contract"] = CONTRACT
    provenance["contact_importer_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    definition = base.definitions[1]
    return compile_native_scene(
        ET.tostring(root, encoding="unicode"),
        identity=definition["id"].split("/assets/")[0],
        name=asset["asset"].replace("-", " ").title(),
        profile=base.profile,
        provenance=provenance,
        asset_info={
            asset["links"][0]["name"]: dict(
                name=definition["name"],
                source=definition["data"]["visual"].get("source"),
                license=definition["data"]["license"],
            )
        },
        extra_resources=base.paths.values(),
    )
