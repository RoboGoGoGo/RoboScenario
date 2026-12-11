"""Prove shared visual geometry across native models with different body IDs."""

import json
from pathlib import Path

import numpy as np

from .native_visual_surface import mesh_surface, primitive_surface


def bind_by_name(model, artifact):
    """Bind a manual room to its robot visual package without moving geometry."""
    import mujoco

    if model.nflex or model.nskin:
        raise ValueError("Qualify named flexible/skinned bindings separately")
    artifact = Path(artifact)
    manifest = json.loads((artifact/"manifest.json").read_text())
    document = json.loads((artifact/"scene.gltf").read_text())
    binary = (artifact/"scene.bin").read_bytes()
    parents = {child:parent for parent,node in enumerate(document["nodes"])
               for child in node.get("children",[])}
    bodies, aliases, geometries, native_geometries = {}, {}, [], set()
    for visual_id, node_id in manifest["body_nodes"].items():
        name = document["nodes"][node_id]["name"]
        native_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)
        if native_id >= 0:
            bodies[str(native_id)] = node_id
            aliases[str(native_id)] = int(visual_id)

    def attribute(index):
        accessor = document["accessors"][index]
        view = document["bufferViews"][accessor["bufferView"]]
        assert accessor["componentType"] == 5126
        width = int(accessor["type"][-1])
        return np.frombuffer(binary, "<f4", count=accessor["count"]*width,
            offset=view.get("byteOffset",0)+accessor.get("byteOffset",0)).reshape(-1,width)

    partitions = {row["mesh"]:row["original_primitive"] for row in manifest.get("source_uv_qualification",{}).get("partitions",[])}
    for row in manifest["surface_records"]:
        node = document["nodes"][row["node"]]
        identity = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, node["name"])
        if identity < 0:
            continue
        primitive = partitions.get(node["mesh"], document["meshes"][node["mesh"]]["primitives"][0])
        if int(model.geom_type[identity]) == mujoco.mjtGeom.mjGEOM_MESH:
            positions, normals, _ = mesh_surface(model, int(model.geom_dataid[identity]))
        else:
            material = int(model.geom_matid[identity])
            uniform = bool(material >= 0 and model.mat_texuniform[material])
            positions, normals, _ = primitive_surface(model.geom_type[identity], model.geom_size[identity], uniform_uv=uniform)
        np.testing.assert_array_equal(attribute(primitive["attributes"]["POSITION"]), np.asarray(positions,dtype="<f4"))
        np.testing.assert_array_equal(attribute(primitive["attributes"]["NORMAL"]), np.asarray(normals,dtype="<f4"))
        np.testing.assert_array_equal(node["translation"], model.geom_pos[identity])
        np.testing.assert_array_equal(node["rotation"], model.geom_quat[identity][[1,2,3,0]])
        body = int(model.geom_bodyid[identity])
        if str(body) not in bodies:
            raise ValueError("Visible native geometry has no shared body binding")
        if document["nodes"][parents[row["node"]]]["name"] != model.body(body).name:
            raise ValueError("A shared visual geometry changed native body ownership")
        geometries.append(row["native_geom_id"])
        native_geometries.add(identity)
    rgba = model.geom_rgba.copy()
    inherited = np.all(rgba == [.5,.5,.5,1],axis=1) & (model.geom_matid >= 0)
    rgba[inherited] = model.mat_rgba[model.geom_matid[inherited]]
    expected = set(np.flatnonzero((model.geom_group != 3) & (rgba[:,3] > 0)))
    if native_geometries != expected:
        raise ValueError("Shared visual package does not cover the exact native manual visibility mask: "+repr(dict(
            missing=[model.geom(int(g)).name for g in sorted(expected-native_geometries)],
            unexpected=[model.geom(int(g)).name for g in sorted(native_geometries-expected)])))
    return manifest | dict(body_nodes=bodies), dict(
        native_body_to_visual_body_ids=aliases, visible_visual_geometry_ids=geometries,
        native_geometry_positions_normals_and_local_poses_bit_exact=True,
        all_visible_native_geometry_bound=True)
