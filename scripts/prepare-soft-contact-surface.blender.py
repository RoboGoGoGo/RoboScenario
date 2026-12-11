"""Coarsen only a physical surface for FEM; the source visual scan stays separate."""

import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--faces", type=int, default=5000)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    args.output.parent.mkdir(parents=True, exist_ok=False)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    bpy.ops.wm.obj_import(filepath=str(args.source.resolve()), forward_axis="Y", up_axis="Z")
    obj = next(o for o in bpy.context.scene.objects if o.type == "MESH")
    original = np.array(
        [
            [float(v) for v in line.split()[1:]]
            for line in args.source.read_text().splitlines()
            if line.startswith("v ")
        ]
    )
    imported = np.array([tuple(obj.matrix_world @ v.co) for v in obj.data.vertices])
    np.testing.assert_allclose(imported, original, rtol=0, atol=5e-8)
    modifier = obj.modifiers.new("Physical continuum surface", "DECIMATE")
    modifier.ratio = min(1.0, args.faces / len(obj.data.polygons))
    modifier.use_collapse_triangulate = True
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
    try:
        mesh.calc_loop_triangles()
        with args.output.open("w") as stream:
            stream.write(
                "# Physical contact candidate only. Full visual scan retained separately.\n"
            )
            for vertex in mesh.vertices:
                stream.write("v %.17g %.17g %.17g\n" % tuple(evaluated.matrix_world @ vertex.co))
            for triangle in mesh.loop_triangles:
                stream.write("f " + " ".join(str(i + 1) for i in triangle.vertices) + "\n")
        print(
            json.dumps(
                dict(
                    physical_faces=len(mesh.loop_triangles),
                    physical_vertices=len(mesh.vertices),
                    original_visual_geometry_modified=False,
                )
            ),
            flush=True,
        )
    finally:
        evaluated.to_mesh_clear()


if __name__ == "__main__":
    main()
