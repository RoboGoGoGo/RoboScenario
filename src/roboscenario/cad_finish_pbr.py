"""Authored CAD finish roles for portable PBR appearance, with no physics edits."""

import copy
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np


def prepare(source, output):
    source, output = Path(source), Path(output)
    qualification = json.loads((source / "qualification.json").read_text())
    if qualification.get("passed") is not True:
        raise ValueError("Use a qualified native visual export")
    manifest = json.loads((source / "scene/manifest.json").read_text())
    for name, expected in manifest["files_sha256"].items():
        if hashlib.sha256((source / "scene" / name).read_bytes()).hexdigest() != expected:
            raise ValueError("The parent visual artifact changed")
    shutil.copytree(source,output,ignore=shutil.ignore_patterns("khronos-validation.json"))
    shutil.copy2(__file__,output / "sources" / Path(__file__).name)
    folder = output / "scene"
    doc = json.loads((folder / "scene.gltf").read_text())
    original = copy.deepcopy(doc)
    binary_sha256 = hashlib.sha256((folder / "scene.bin").read_bytes()).hexdigest()
    records = []
    for index, material in enumerate(doc["materials"]):
        match = re.fullmatch(r"cad_.+_(steel|enamel|sage|glass)",material.get("name",""))
        if match is None:
            continue
        role = match.group(1)
        pbr = material["pbrMetallicRoughness"]
        if any(key.endswith("Texture") for key in pbr):
            raise ValueError("Preserve authored source maps when qualifying textured CAD finishes")
        before = copy.deepcopy(material)
        if role == "steel":
            pbr["metallicFactor"] = 1
            pbr["roughnessFactor"] = min(pbr["roughnessFactor"],.35)
        elif role in ("enamel","sage"):
            pbr["metallicFactor"] = 0
            pbr["roughnessFactor"] = .28 if role == "enamel" else .42
            material.setdefault("extensions",{})["KHR_materials_clearcoat"] = dict(clearcoatFactor=.7 if role=="enamel" else .25,clearcoatRoughnessFactor=.12 if role=="enamel" else .2)
        else:
            thicknesses = []
            for mesh in doc["meshes"]:
                for primitive in mesh["primitives"]:
                    if primitive.get("material") == index:
                        a = doc["accessors"][primitive["attributes"]["POSITION"]]
                        extents = np.asarray(a["max"])-a["min"]
                        thicknesses.append(float(extents.min()))
            if not thicknesses or not all(.0005 < value < .03 for value in thicknesses):
                raise ValueError("Qualify glass volume against the actual thin CAD part dimensions")
            # Glass tint becomes absorption through a volume. Alpha blending
            # alone incorrectly removes its surface reflection as it clears.
            tint = pbr["baseColorFactor"][:3]
            pbr.update(baseColorFactor=[1,1,1,1],metallicFactor=0,roughnessFactor=.06)
            material.pop("alphaMode",None)
            material["doubleSided"] = False
            material.setdefault("extensions",{}).update({
                "KHR_materials_transmission":dict(transmissionFactor=.98),
                "KHR_materials_ior":dict(ior=1.5),
                "KHR_materials_volume":dict(thicknessFactor=float(np.mean(thicknesses)),attenuationColor=tint,attenuationDistance=.5),
            })
        records.append(dict(material=material["name"],index=index,role=role,before=before,after=copy.deepcopy(material)))
    if not records or {r["role"] for r in records} != {"steel","enamel","sage","glass"}:
        raise ValueError("The declared native CAD material roles were not present")
    extensions = {key for m in doc["materials"] for key in m.get("extensions",{})}
    doc["extensionsUsed"] = sorted(set(doc.get("extensionsUsed",[])) | extensions)
    restored = copy.deepcopy(doc)
    restored["extensionsUsed"] = original["extensionsUsed"]
    for row in records:
        restored["materials"][row["index"]] = row["before"]
    assert restored == original
    assert hashlib.sha256((folder / "scene.bin").read_bytes()).hexdigest() == binary_sha256
    (folder / "scene.gltf").write_text(json.dumps(doc) + "\n")
    manifest["cad_finishes"] = dict(
        authored_materials=records,geometry_and_uv_unchanged=True,
        original_native_binary_sha256=binary_sha256,
        glass_thickness_from_native_mesh_bounds=True,
        measured_optical_properties=False,physical_material_calibrated=False,
        current_room_promoted=False,
    )
    manifest["files_sha256"] = {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json"}
    (folder / "manifest.json").write_text(json.dumps(manifest,indent=2) + "\n")
    result = qualification | dict(cad_finishes=manifest["cad_finishes"],browser_renderer_qualified=False,current_room_promoted=False)
    (output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
    return dict(passed=True,material_roles=len(records),entire_native_geometry_binary_unchanged=True,current_room_promoted=False)
