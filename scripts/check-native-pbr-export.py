#!/usr/bin/env python3
"""Native visual geometry/texture/pose parity for a private browser PBR bridge."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from roboscenario.laundry_rover_view import LaundryRoverView
from roboscenario.native_gltf import NativeGLTF
from roboscenario.native_visual_surface import mesh_surface


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--room",choices=("laundry","bedroom","living-room"),default="laundry")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    for name in ("native_gltf.py", "native_visual_surface.py", "native_rod_visual.py"):
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    started = time.monotonic()
    view = None
    try:
        builder_class = NativeGLTF
        if args.room == "living-room":
            from roboscenario.living_native_pbr import LivingExportView, LivingGLTF

            shutil.copy2(source / "living_native_pbr.py", args.output / "sources/living_native_pbr.py")
            view = LivingExportView()
            builder_class = LivingGLTF
        elif args.room == "bedroom":
            from roboscenario.material_rover_view import MaterialRoverView

            view = MaterialRoverView(current=True)
        else:
            view = LaundryRoverView(current=True)
        m, d = view.model, view.data
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        before = np.empty(mujoco.mj_stateSize(m, signature))
        mujoco.mj_getState(m, d, before, signature)
        caches = {name:getattr(d, name).copy() for name in ("qacc", "qacc_warmstart", "efc_force", "qfrc_constraint")}
        scratch = mujoco.MjData(m)
        mujoco.mj_setState(m, scratch, before, signature)
        mujoco.mj_forward(m, scratch)
        builder = builder_class(m, scratch, args.output / "scene")
        manifest = builder.export()
        doc, buffer = builder.doc, builder.buffer

        def attribute(index):
            accessor = doc["accessors"][index]
            block = doc["bufferViews"][accessor["bufferView"]]
            width = int(accessor["type"][-1])
            return np.frombuffer(buffer, dtype="<f4", count=accessor["count"]*width, offset=block["byteOffset"]).reshape(-1, width)

        def transform(node):
            matrix = np.eye(4)
            matrix[:3, :3] = Rotation.from_quat(node["rotation"]).as_matrix()
            matrix[:3, 3] = node["translation"]
            return matrix

        peak_world_error, imported_faces, imported_geoms = 0.0, 0, 0
        for row in manifest["surface_records"]:
            g, node = row["native_geom_id"], doc["nodes"][row["node"]]
            attributes = doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]
            body = doc["nodes"][builder.bodies[int(m.geom_bodyid[g])]]
            pose = transform(body) @ transform(node)
            p = attribute(attributes["POSITION"])
            rendered = p @ pose[:3, :3].T + pose[:3, 3]
            actual = p @ scratch.geom_xmat[g].reshape(3, 3).T + scratch.geom_xpos[g]
            error = float(np.abs(rendered-actual).max())
            peak_world_error = max(peak_world_error, error)
            assert error < 1e-11, (g, error)
            if row["source"] == "native imported mesh":
                expected = mesh_surface(m, int(m.geom_dataid[g]))
                np.testing.assert_array_equal(p, expected[0])
                np.testing.assert_array_equal(attribute(attributes["NORMAL"]), expected[1])
                if expected[2] is not None:
                    np.testing.assert_array_equal(attribute(attributes["TEXCOORD_0"]), expected[2])
                assert row["faces"] == row["source_faces"]
                imported_faces += row["faces"]
                imported_geoms += 1
        groups = np.asarray(getattr(view,"visible_groups",(True,True,True,False,True,True)))
        rgba = m.geom_rgba.copy()
        inherited = np.all(rgba == [.5,.5,.5,1],axis=1) & (m.geom_matid >= 0)
        rgba[inherited] = m.mat_rgba[m.geom_matid[inherited]]
        expected_ids = set(np.flatnonzero(groups[m.geom_group] & (rgba[:, 3] > 0)))
        for name in getattr(view,"force_visible_names",()):
            identity = mujoco.mj_name2id(m,mujoco.mjtObj.mjOBJ_GEOM,name)
            assert identity >= 0 and rgba[identity,3] > 0
            expected_ids.add(identity)
        exported_ids = {row["native_geom_id"] for row in manifest["surface_records"]}
        assert exported_ids == expected_ids, dict(
            missing=[m.geom(int(g)).name for g in sorted(expected_ids-exported_ids)],
            unexpected=[m.geom(int(g)).name for g in sorted(exported_ids-expected_ids)],
            expected=len(expected_ids),exported=len(exported_ids))
        from roboscenario.native_rod_visual import rod_nodes

        assert len(manifest["rod_bindings"]) == int(sum(m.flex_dim==1))
        for binding in manifest["rod_bindings"]:
            points,edges,radius = rod_nodes(m,scratch,binding["native_flex_id"])
            np.testing.assert_array_equal(binding["edge_vertex_ids"],edges)
            assert radius == binding["radius_m"]
            assert len(binding["node_spheres"]) == len(points)
            for p,node in zip(points,binding["node_spheres"]):
                np.testing.assert_array_equal(doc["nodes"][node]["translation"],p)
                a = doc["meshes"][doc["nodes"][node]["mesh"]]["primitives"][0]["attributes"]
                np.testing.assert_allclose(np.linalg.norm(attribute(a["POSITION"]),axis=1),radius,atol=1e-10)
            for (a,b),node in zip(edges,binding["edge_cylinders"]):
                definition = doc["nodes"][node]
                pose = transform(definition)
                endpoints = np.array([[0,0,-.5],[0,0,.5]])*definition["scale"]
                rendered = endpoints@pose[:3,:3].T+pose[:3,3]
                np.testing.assert_allclose(rendered,points[[a,b]],atol=1e-12)
        for record in manifest["textures"]:
            if not record["source"].startswith("native tex_data:"):
                assert hashlib.sha256(Path(record["source"]).read_bytes()).hexdigest() == record["sha256"]
                continue
            tid = int(record["source"].split(":")[-1])
            first, width, height, channels = (int(getattr(m, "tex_"+field)[tid]) for field in ("adr", "width", "height", "nchannel"))
            actual = np.asarray(Image.open(builder.output / record["uri"]))
            np.testing.assert_array_equal(actual.reshape(-1), m.tex_data[first:first+width*height*channels])
        after = np.empty_like(before)
        mujoco.mj_getState(m, d, after, signature)
        np.testing.assert_array_equal(after, before)
        for name, old in caches.items():
            np.testing.assert_array_equal(getattr(d, name), old)
        np.savez(args.output / "native-initial-state.npz", state=before, signature=int(signature))
        result = dict(
            passed=True,room=args.room,native_version=mujoco.__version__,scene_sha256=view.scene.lock()["scene_sha256"], native_model_sha256=view.identity,
            imported_visual_geometries=imported_geoms, imported_visual_triangles=imported_faces,
            imported_positions_normals_uv_bit_exact=True,
            maximum_world_pose_error_m=peak_world_error,
            all_visible_native_geometry_included=True,
            native_rod_nodes_endpoints_and_radius_preserved=True,
            native_rod_flexes=len(manifest["rod_bindings"]),
            original_appearance_map_bytes_preserved=True,
            executing_state_and_solver_caches_unchanged=True,
            artifact="scene/scene.gltf", elapsed_wall_s=time.monotonic()-started,
            browser_renderer_qualified=False, current_room_promoted=False,
            recording=False, generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result), flush=True)
    except Exception as error:
        (args.output / "failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2)+"\n")
        raise
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
