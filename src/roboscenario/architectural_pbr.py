"""Explicit architectural appearance candidate over unchanged native geometry.

This private glTF style changes only named architectural materials and their
UVs. It is not a change to the executing native scene or a sensor qualification.
"""

import copy
import hashlib
import json
import shutil
import struct
import zlib
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ARCHITECTURE = {
    "room_floor": "interior_tiles",
    "left_wall": "painted_plaster_wall",
    "rear_wall": "painted_plaster_wall",
    "rear_wall_right": "painted_plaster_wall",
    "rear_wall_below": "painted_plaster_wall",
    "rear_wall_above": "painted_plaster_wall",
}


def portable_png(payload):
    """Remove unsupported ancillary metadata, keeping pixel chunks byte exact.

    glTF assigns texture color spaces by material role. Source ICC/gamma tags
    must not override that interpretation, particularly for normal/data maps.
    Original files remain alongside this derivative; no pixels are re-encoded.
    """
    if payload[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Use original PNG architectural maps")
    kept, offset = [payload[:8]], 8
    while offset < len(payload):
        length = struct.unpack(">I",payload[offset:offset+4])[0]
        end = offset+length+12
        chunk = payload[offset:end]
        kind = chunk[4:8]
        if len(chunk) != length+12 or zlib.crc32(chunk[4:-4]) != struct.unpack(">I",chunk[-4:])[0]:
            raise ValueError("Corrupt PNG source chunk")
        if kind in (b"IHDR",b"PLTE",b"IDAT",b"IEND",b"tRNS"):
            kept.append(chunk)
        offset = end
    return b"".join(kept)


def metric_uv(positions, normals, repeat_dimensions_m):
    """Box-face UVs in world metres keep seams aligned across separate wall pieces."""
    p, n = np.asarray(positions), np.asarray(normals)
    dimensions = np.asarray(repeat_dimensions_m)
    if p.ndim != 2 or p.shape != n.shape or p.shape[1] != 3 or dimensions.shape != (2,) or not (dimensions > 0).all():
        raise ValueError("Use planar native surfaces and positive physical map dimensions")
    axes = np.argmax(np.abs(n), axis=1)
    uv = np.empty((len(p), 2))
    for axis in range(3):
        # Horizontal faces use X/Y; vertical faces use horizontal/Z.
        pair = ((1, 2), (0, 2), (0, 1))[axis]
        rows = axes == axis
        uv[rows] = p[rows][:, pair] / dimensions
    return uv.astype("<f4")


def prepare(input_folder, material_folder, output_folder, *, architecture=None):
    architecture = ARCHITECTURE if architecture is None else architecture
    if not isinstance(architecture,dict) or not architecture or not all(
        isinstance(name,str) and isinstance(asset,str) for name,asset in architecture.items()
    ):
        raise ValueError("Declare the exact native architectural surfaces and material assets")
    source, materials, output = map(Path, (input_folder, material_folder, output_folder))
    qualification = json.loads((source / "qualification.json").read_text())
    if qualification.get("passed") is not True:
        raise ValueError("Use an independently qualified native geometry export")
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / "scene", output / "scene", ignore=shutil.ignore_patterns("khronos-validation.json"))
    shutil.copytree(source / "sources", output / "sources")
    shutil.copy2(__file__, output / "sources" / Path(__file__).name)
    if (source / "licenses").is_dir():
        shutil.copytree(source / "licenses", output / "licenses")
    folder = output / "scene"
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, digest in manifest["files_sha256"].items():
        if name == "khronos-validation.json":
            continue
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError("The qualified source artifact changed")
    doc = json.loads((folder / "scene.gltf").read_text())
    original_doc = copy.deepcopy(doc)
    original = (folder / "scene.bin").read_bytes()
    buffer = bytearray(original)

    def attribute(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        assert a["componentType"] == 5126
        width = int(a["type"][-1])
        return np.frombuffer(original, "<f4", count=a["count"]*width, offset=v.get("byteOffset",0)+a.get("byteOffset",0)).reshape(-1,width)

    def transform(node):
        assert "matrix" not in node and "scale" not in node
        matrix = np.eye(4)
        matrix[:3,:3] = Rotation.from_quat(node.get("rotation", [0,0,0,1])).as_matrix()
        matrix[:3,3] = node.get("translation", [0,0,0])
        return matrix

    parents = {child:i for i,node in enumerate(doc["nodes"]) for child in node.get("children",[])}
    authored, material_cache = [], {}
    for row in manifest["surface_records"]:
        node = doc["nodes"][row["node"]]
        asset = architecture.get(node["name"])
        if asset is None:
            continue
        assert row["source"] == "native analytic primitive"
        receipt = json.loads((materials / asset / "manifest.json").read_text())
        if receipt["license"] != "CC0-1.0" or not receipt["original_map_bytes_preserved"] or receipt["maps_resampled"]:
            raise ValueError("Use the attributed original architectural maps")
        if asset not in material_cache:
            textures = {}
            for role, record in receipt["maps"].items():
                path = materials / asset / record["file"]
                original_map = path.read_bytes()
                if hashlib.sha256(original_map).hexdigest() != record["sha256"]:
                    raise ValueError("Architectural source map changed")
                payload = portable_png(original_map)
                digest = hashlib.sha256(payload).hexdigest()
                name = "architecture-" + digest + ".png"
                (folder / name).write_bytes(payload)
                retained = output / "sources" / "architecture" / asset
                retained.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, retained / path.name)
                image = len(doc["images"])
                doc["images"].append(dict(uri=name))
                textures[role] = len(doc["textures"])
                doc["textures"].append(dict(source=image, sampler=0))
                manifest["textures"].append(dict(uri=name,source=str(path.resolve()),role=role,dimensions=record["dimensions"],sha256=digest,source_sha256=record["sha256"],png_pixel_chunks_unchanged=True,resampled=False))
            index = len(doc["materials"])
            doc["materials"].append(dict(
                name="CC0 " + asset, doubleSided=True,
                pbrMetallicRoughness=dict(baseColorFactor=[1,1,1,1],metallicFactor=1,roughnessFactor=1,
                    baseColorTexture=dict(index=textures["color"]),
                    metallicRoughnessTexture=dict(index=textures["occlusion_roughness_metallic"])),
                normalTexture=dict(index=textures["normal"]),
                occlusionTexture=dict(index=textures["occlusion_roughness_metallic"]),
            ))
            material_cache[asset] = index
            licenses = output / "licenses" / "architecture"
            licenses.mkdir(parents=True, exist_ok=True)
            shutil.copy2(materials / asset / "manifest.json", licenses / (asset + ".json"))
        primitive = doc["meshes"][node["mesh"]]["primitives"][0]
        a = primitive["attributes"]
        pose = transform(doc["nodes"][parents[row["node"]]] ) @ transform(node)
        p = attribute(a["POSITION"]) @ pose[:3,:3].T + pose[:3,3]
        n = attribute(a["NORMAL"]) @ pose[:3,:3].T
        uv = metric_uv(p,n,receipt["repeat_dimensions_m"])
        view = len(doc["bufferViews"])
        doc["bufferViews"].append(dict(buffer=0,byteOffset=len(buffer),byteLength=uv.nbytes,target=34962))
        buffer.extend(uv.tobytes())
        accessor = len(doc["accessors"])
        doc["accessors"].append(dict(bufferView=view,componentType=5126,count=len(uv),type="VEC2",min=uv.min(0).tolist(),max=uv.max(0).tolist()))
        a["TEXCOORD_0"] = accessor
        a.pop("TANGENT",None)
        primitive["material"] = material_cache[asset]
        authored.append(dict(geometry=node["name"],asset=asset,node=row["node"],native_geom_id=row["native_geom_id"],repeat_dimensions_m=receipt["repeat_dimensions_m"]))
    assert {r["geometry"] for r in authored} == set(architecture)
    # Independent structural proof: undo the explicitly declared changes.
    restored = copy.deepcopy(doc)
    for key in ("accessors","bufferViews","materials","images","textures"):
        restored[key] = restored[key][:len(original_doc[key])]
    for row in authored:
        mesh = restored["nodes"][row["node"]]["mesh"]
        restored["meshes"][mesh] = original_doc["meshes"][mesh]
    assert restored == original_doc
    assert buffer[:len(original)] == original
    doc["buffers"][0]["byteLength"] = len(buffer)
    (folder / "scene.bin").write_bytes(buffer)
    (folder / "scene.gltf").write_text(json.dumps(doc) + "\n")
    manifest["architectural_appearance"] = dict(
        authored=authored,geometry_positions_normals_unchanged=True,
        original_buffer_prefix_sha256=hashlib.sha256(original).hexdigest(),
        physical_repeat_dimensions=True,native_sensor_appearance_changed=False,
        native_sensor_appearance_parity_qualified=False,current_room_promoted=False,
    )
    manifest["files_sha256"] = {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json"}
    (folder / "manifest.json").write_text(json.dumps(manifest,indent=2) + "\n")
    result = qualification | dict(
        architectural_appearance=manifest["architectural_appearance"],
        source_qualification_sha256=hashlib.sha256((source / "qualification.json").read_bytes()).hexdigest(),
        browser_renderer_qualified=False,current_room_promoted=False,
    )
    (output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
    return result
