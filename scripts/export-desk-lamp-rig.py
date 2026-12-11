"""Run with the isolated Blender to retain the CC0 lamp's separate moving parts.

The plain glTF flattens its mechanism. This preparation keeps evaluated visual
detail, UVs, normals, control pivots and source weights for native joint authoring.
It writes an asset candidate, not a qualified room model or robot recording.
"""

import hashlib
import json
from pathlib import Path

import bpy


def main():
    root = Path(__file__).resolve().parents[1]
    source = root / "runs/asset-sources/polyhaven/desk_lamp_arm_01"
    record = json.loads((source / "files.json").read_text())["blend"]["4k"]["blend"]
    blend = source / "desk_lamp_arm_01_4k.blend"
    if hashlib.md5(blend.read_bytes()).hexdigest() != record["md5"]:
        raise ValueError("Source rig checksum mismatch.")
    target = root / "runs/asset-candidates/desk-lamp-rig"
    target.mkdir(parents=True, exist_ok=False)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    rig = bpy.data.objects["rig_lamp"]
    graph = bpy.context.evaluated_depsgraph_get()
    parts = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.name.startswith("geo_") or obj.hide_render:
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        try:
            mesh.calc_loop_triangles()
            matrix = evaluated.matrix_world
            normal_matrix = matrix.to_3x3().inverted().transposed()
            path = target / (obj.name + ".obj")
            weights = {
                g.name: [
                    [v.index, group.weight]
                    for v in obj.data.vertices
                    for group in v.groups
                    if group.group == g.index and group.weight > 0
                ]
                for g in obj.vertex_groups
            }
            uv = mesh.uv_layers.active
            if uv is None:
                raise ValueError("Source lamp part is missing its UVs: " + obj.name)
            with path.open("w") as output:
                output.write("# Original evaluated source detail; no decimation.\n")
                # Per-corner export retains UV seams and authored split normals.
                for tri in mesh.loop_triangles:
                    for loop_id in tri.loops:
                        loop = mesh.loops[loop_id]
                        point = matrix @ mesh.vertices[loop.vertex_index].co
                        normal = (normal_matrix @ mesh.corner_normals[loop_id].vector).normalized()
                        texcoord = uv.data[loop_id].uv
                        output.write("v %.10g %.10g %.10g\n" % tuple(point))
                        output.write("vt %.10g %.10g\n" % tuple(texcoord))
                        output.write("vn %.10g %.10g %.10g\n" % tuple(normal))
                material = None
                for index, tri in enumerate(mesh.loop_triangles):
                    if tri.material_index != material:
                        material = tri.material_index
                        output.write(f"usemtl source_{material}\n")
                    ids = [3 * index + i + 1 for i in range(3)]
                    output.write("f " + " ".join(f"{i}/{i}/{i}" for i in ids) + "\n")
            parts.append(
                dict(
                    mesh=path.name,
                    faces=len(mesh.loop_triangles),
                    materials=[
                        slot.material.name if slot.material else None for slot in obj.material_slots
                    ],
                    source_weights=weights,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                )
            )
        finally:
            evaluated.to_mesh_clear()
    bones = {
        bone.name: dict(
            parent=bone.parent.name if bone.parent else None,
            head=list(rig.matrix_world @ bone.head),
            tail=list(rig.matrix_world @ bone.tail),
            matrix=[list(row) for row in rig.matrix_world @ bone.matrix],
            constraints=[dict(type=c.type, name=c.name) for c in bone.constraints],
        )
        for bone in rig.pose.bones
    }
    catalog = json.loads((source / "info.json").read_text())
    receipt = dict(
        asset="desk_lamp_arm_01",
        source_url="https://polyhaven.com/a/desk_lamp_arm_01",
        license="CC0-1.0",
        authors=catalog["authors"],
        source_rig_sha256=hashlib.sha256(blend.read_bytes()).hexdigest(),
        blender=bpy.app.version_string,
        geometry_decimated=False,
        native_mechanism_qualified=False,
        parts=parts,
        bones=bones,
    )
    (target / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(dict(parts=len(parts), faces=sum(p["faces"] for p in parts), target=str(target)))
    )


if __name__ == "__main__":
    main()
