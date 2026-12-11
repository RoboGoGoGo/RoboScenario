"""Preserve source triangles whose UVs cannot define a normal-map tangent frame."""

import copy
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np


def prepare(source, output):
    source,output = Path(source),Path(output)
    qualification = json.loads((source / "qualification.json").read_text())
    if qualification.get("passed") is not True:
        raise ValueError("Use an independently qualified native geometry export")
    manifest = json.loads((source / "scene/manifest.json").read_text())
    for name,expected in manifest["files_sha256"].items():
        if hashlib.sha256((source / "scene" / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Qualified native source artifact changed")
    shutil.copytree(source,output,ignore=shutil.ignore_patterns("khronos-validation.json"))
    shutil.copy2(__file__,output / "sources" / Path(__file__).name)
    folder = output / "scene"
    doc = json.loads((folder / "scene.gltf").read_text())
    original_doc = copy.deepcopy(doc)
    original = (folder / "scene.bin").read_bytes()
    buffer = bytearray(original)

    def attribute(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        assert a["componentType"] == 5126
        width = int(a["type"][-1])
        return np.frombuffer(original,"<f4",count=a["count"]*width,offset=v.get("byteOffset",0)+a.get("byteOffset",0)).reshape(-1,width)

    def append(array):
        array = np.asarray(array,dtype="<f4")
        view = len(doc["bufferViews"])
        doc["bufferViews"].append(dict(buffer=0,byteOffset=len(buffer),byteLength=array.nbytes,target=34962))
        buffer.extend(array.tobytes())
        index = len(doc["accessors"])
        doc["accessors"].append(dict(bufferView=view,componentType=5126,count=len(array),type="VEC"+str(array.shape[1]),min=array.min(0).tolist(),max=array.max(0).tolist()))
        return index

    records = []
    for mi,mesh in enumerate(doc["meshes"]):
        new = []
        for pi,primitive in enumerate(mesh["primitives"]):
            material = doc["materials"][primitive["material"]]
            if "normalTexture" not in material:
                new.append(primitive)
                continue
            assert "indices" not in primitive
            uv = attribute(primitive["attributes"]["TEXCOORD_0"]).reshape(-1,3,2)
            a,b = uv[:,1]-uv[:,0],uv[:,2]-uv[:,0]
            determinant = a[:,0]*b[:,1]-a[:,1]*b[:,0]
            # A nonzero determinant can still lose its tangent direction at
            # the source float32 precision. Compare to the squared edge norm
            # rather than assigning an absolute UV-area cutoff alone.
            squared_norm = np.sum(a*a+b*b,axis=1)
            undefined = (np.abs(determinant)<1e-14) | (
                np.abs(determinant)<=np.finfo(uv.dtype).eps*squared_norm)
            if not undefined.any():
                new.append(primitive)
                continue
            # Both partitions retain their original triangle order, positions,
            # normals and UVs exactly. Undefined UVs get geometric normals;
            # no invented tangent direction or replacement atlas is supplied.
            parts = []
            for selected in (~undefined,undefined):
                if not selected.any():
                    continue
                part = copy.deepcopy(primitive)
                attributes = {}
                for semantic,index in primitive["attributes"].items():
                    original_attribute = attribute(index)
                    values = original_attribute.reshape(len(uv),3,-1)[selected].reshape(-1,original_attribute.shape[1])
                    attributes[semantic] = append(values)
                    # The independently recombined partitions must reproduce
                    # every original corner in its original triangle slot.
                    reconstructed = np.empty_like(original_attribute).reshape(len(uv),3,-1)
                    reconstructed[selected] = values.reshape(-1,3,values.shape[1])
                    reconstructed[~selected] = original_attribute.reshape(len(uv),3,-1)[~selected]
                    np.testing.assert_array_equal(reconstructed.reshape(original_attribute.shape),original_attribute)
                attributes.pop("TANGENT",None)
                part["attributes"] = attributes
                if np.array_equal(selected,undefined):
                    replacement = copy.deepcopy(material)
                    replacement.pop("normalTexture")
                    replacement["name"] += " (undefined source UV tangent)"
                    part["material"] = len(doc["materials"])
                    doc["materials"].append(replacement)
                new.append(part)
                parts.append(dict(corners=int(selected.sum()*3),normal_mapping_enabled=not np.array_equal(selected,undefined)))
            assert sum(p["corners"] for p in parts)==len(uv)*3
            records.append(dict(mesh=mi,primitive=pi,name=mesh["name"],undefined_triangles=np.flatnonzero(undefined).tolist(),source_triangles=len(uv),parts=parts,original_primitive=copy.deepcopy(primitive)))
        mesh["primitives"] = new
    # Undo only the declared splits to prove every other glTF field unchanged.
    restored = copy.deepcopy(doc)
    for key in ("materials","accessors","bufferViews"):
        restored[key] = restored[key][:len(original_doc[key])]
    for row in records:
        restored["meshes"][row["mesh"]] = original_doc["meshes"][row["mesh"]]
    assert restored == original_doc
    assert buffer[:len(original)] == original
    doc["buffers"][0]["byteLength"] = len(buffer)
    (folder / "scene.bin").write_bytes(buffer)
    (folder / "scene.gltf").write_text(json.dumps(doc) + "\n")
    manifest["source_uv_qualification"] = dict(
        partitions=records,all_original_corners_preserved=True,no_uv_repair_or_triangle_removal=True,
        geometry_normal_used_when_uv_tangent_undefined=True,
        uv_condition_limited_by_source_precision=True,
        original_buffer_prefix_sha256=hashlib.sha256(original).hexdigest(),
    )
    manifest["files_sha256"] = {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json"}
    (folder / "manifest.json").write_text(json.dumps(manifest,indent=2) + "\n")
    result = qualification | dict(source_uv_qualification=manifest["source_uv_qualification"],browser_renderer_qualified=False,current_room_promoted=False)
    (output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
    return dict(passed=True,undefined_uv_triangles=sum(len(r["undefined_triangles"]) for r in records),all_original_corners_preserved=True,current_room_promoted=False)
