"""Export full source corner weights and evaluated wire paths with isolated Blender.

These are mechanism authoring inputs, not a qualified simulation or recording.
The earlier full-detail OBJ export remains unchanged.
"""

import hashlib
import json
from pathlib import Path

import bpy
import numpy as np


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    source = root / "runs/asset-sources/polyhaven/desk_lamp_arm_01"
    previous = root / "runs/asset-candidates/desk-lamp-rig"
    manifest = json.loads((previous / "manifest.json").read_text())
    blend = source / "desk_lamp_arm_01_4k.blend"
    if sha(blend) != manifest["source_rig_sha256"]:
        raise ValueError("The pinned original lamp rig changed.")
    out = root / "runs/asset-candidates/desk-lamp-native-bindings-v1"
    out.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    graph = bpy.context.evaluated_depsgraph_get()
    parts = []
    for part in manifest["parts"]:
        obj = bpy.data.objects[Path(part["mesh"]).stem]
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        try:
            mesh.calc_loop_triangles()
            matrix = evaluated.matrix_world
            normal_matrix = matrix.to_3x3().inverted().transposed()
            uv = mesh.uv_layers.active
            positions, normals, texcoords, weights, material_ids = [], [], [], [], []
            groups = [g.name for g in obj.vertex_groups]
            for triangle in mesh.loop_triangles:
                material_ids.append(triangle.material_index)
                for loop_id in triangle.loops:
                    vertex = mesh.vertices[mesh.loops[loop_id].vertex_index]
                    positions.append(tuple(matrix @ vertex.co))
                    normals.append(
                        tuple((normal_matrix @ mesh.corner_normals[loop_id].vector).normalized())
                    )
                    texcoords.append(tuple(uv.data[loop_id].uv))
                    row = np.zeros(len(groups), dtype=np.float64)
                    for group in vertex.groups:
                        row[group.group] = group.weight
                    weights.append(row)
            positions = np.asarray(positions, dtype=np.float64)
            # Independently match the retained full OBJ, including all UV seams.
            original_positions = []
            original_uv = []
            obj_path = previous / part["mesh"]
            if sha(obj_path) != part["sha256"]:
                raise ValueError("The pinned full-detail visual export changed.")
            for line in obj_path.read_text().splitlines():
                if line.startswith("v "):
                    original_positions.append([float(v) for v in line.split()[1:]])
                elif line.startswith("vt "):
                    original_uv.append([float(v) for v in line.split()[1:]])
            if len(positions) != 3 * part["faces"]:
                raise ValueError("Source triangle count changed.")
            np.testing.assert_allclose(positions, original_positions, atol=1e-9, rtol=0)
            np.testing.assert_allclose(texcoords, original_uv, atol=1e-9, rtol=0)
            path = out / (obj.name + ".npz")
            np.savez_compressed(
                path,
                positions=positions,
                normals=np.asarray(normals),
                texcoords=np.asarray(texcoords),
                weights=np.asarray(weights),
                faces=np.arange(len(positions), dtype=np.int32).reshape(-1, 3),
                material_ids=np.asarray(material_ids, dtype=np.int32),
            )
            parts.append(
                dict(
                    mesh=part["mesh"],
                    original_obj_sha256=part["sha256"],
                    binding_file=path.name,
                    binding_sha256=sha(path),
                    groups=groups,
                    source_faces=part["faces"],
                    materials=part["materials"],
                    original_geometry_and_uv_match=True,
                )
            )
        finally:
            evaluated.to_mesh_clear()
    wires = []
    for name in ("cur_middle_wire", "cur_top_wire"):
        obj = bpy.data.objects[name]
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        try:
            if len(mesh.polygons):
                raise ValueError("The wire authoring path must remain a centreline.")
            path = out / (name + ".npz")
            np.savez_compressed(
                path,
                positions=np.asarray([tuple(evaluated.matrix_world @ v.co) for v in mesh.vertices]),
                edges=np.asarray([tuple(e.vertices) for e in mesh.edges], dtype=np.int32),
            )
            wires.append(
                dict(
                    name=name,
                    file=path.name,
                    sha256=sha(path),
                    vertices=len(mesh.vertices),
                    edges=len(mesh.edges),
                )
            )
        finally:
            evaluated.to_mesh_clear()
    receipt = dict(
        format="roboscenario-native-lamp-bindings-v1",
        asset=manifest["asset"],
        source_url=manifest["source_url"],
        license=manifest["license"],
        authors=manifest["authors"],
        source_rig_sha256=manifest["source_rig_sha256"],
        bones=manifest["bones"],
        parts=parts,
        wire_paths=wires,
        geometry_decimated=False,
        native_mechanism_qualified=False,
        recording=False,
    )
    (out / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                parts=len(parts),
                faces=sum(p["source_faces"] for p in parts),
                wires=wires,
                geometry_decimated=False,
                native_mechanism_qualified=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
