#!/usr/bin/env python3
"""Export exact native switch states, light mounts and initially hidden visuals."""

import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.domestic import DomesticRoom
from roboscenario.native_gltf import NativeGLTF


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room", choices=("bedroom", "living-room"), default="bedroom")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    manual, robot = None, None
    try:
        if args.room == "bedroom":
            from roboscenario.bedroom_pbr_manual import PBRManualBedroom
            from roboscenario.bedroom_pbr_view import ARTIFACT
            from roboscenario.material_rover_view import MaterialRoverView

            manual, robot = PBRManualBedroom(), MaterialRoverView(current=True)
        else:
            from roboscenario.living_native_pbr import LivingExportView
            from roboscenario.living_pbr_manual import PBRManualLiving
            from roboscenario.living_pbr_web import ARTIFACT

            # Construct the robot before the manual room: robosuite's native
            # procedural textures consume process-global random state.
            robot = LivingExportView()
            manual = PBRManualLiving()
        expected = json.loads((ARTIFACT.parent / "qualification.json").read_text())
        assert robot.identity == expected["native_model_sha256"], "Native visual model changed"
        assert type(manual).switch is DomesticRoom.switch
        m, d = manual.model, manual.data
        manifest = json.loads((ARTIFACT / "manifest.json").read_text())
        document = json.loads((ARTIFACT / "scene.gltf").read_text())
        body_ids = {
            document["nodes"][node]["name"]: int(identity)
            for identity, node in manifest["body_nodes"].items()
        }
        visual_names = {
            document["nodes"][row["node"]]["name"] for row in manifest["surface_records"]
        }
        original_switches = manual.switches.copy()
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        original = np.empty(mujoco.mj_stateSize(m, signature))
        mujoco.mj_getState(m, d, original, signature)
        physics = {
            name: getattr(m, name).copy()
            for name in (
                "body_mass",
                "body_inertia",
                "body_pos",
                "body_quat",
                "geom_type",
                "geom_pos",
                "geom_quat",
                "geom_size",
                "geom_contype",
                "geom_conaffinity",
            )
        }

        def visual_state():
            return dict(
                rgba=m.mat_rgba.copy(), emission=m.mat_emission.copy(), active=m.light_active.copy()
            )

        switches, affected_materials = {}, set()
        for key in manual.switches:
            manual.switch(key, False)
            off = visual_state()
            manual.switch(key, True)
            on = visual_state()
            materials = np.flatnonzero(
                np.any(on["rgba"] != off["rgba"], axis=1) | (on["emission"] != off["emission"])
            )
            lights = np.flatnonzero(on["active"] != off["active"])
            assert len(lights) == 1
            light = int(lights[0])
            assert int(m.light_mode[light]) == 0, "Qualify tracked light modes separately"
            body = m.body(int(m.light_bodyid[light])).name
            robot_light = robot.model.light(m.light(light).name).id
            if hasattr(m, "light_type"):
                kind = str(mujoco.mjtLightType(int(m.light_type[light]))).lower()
                kind = (
                    "directional"
                    if "directional" in kind
                    else "point"
                    if "point" in kind
                    else "spot"
                )
            else:
                kind = "directional" if m.light_directional[light] else "spot"
            channels = {
                m.material(int(i)).name: dict(
                    off=dict(rgba=off["rgba"][i].tolist(), emission=float(off["emission"][i])),
                    on=dict(rgba=on["rgba"][i].tolist(), emission=float(on["emission"][i])),
                )
                for i in materials
            }
            affected_materials.update(map(int, materials))
            switches[key] = dict(
                manual_default=bool(original_switches[key]),
                robot_default=bool(robot.model.light_active[robot_light]),
                materials=channels,
                light=dict(
                    name=m.light(light).name,
                    visual_body_id=body_ids[body],
                    kind=kind,
                    position_m=m.light_pos[light].tolist(),
                    direction=m.light_dir[light].tolist(),
                    diffuse_rgb=m.light_diffuse[light].tolist(),
                    cutoff_deg=float(m.light_cutoff[light]),
                    native_castshadow=bool(m.light_castshadow[light]),
                    authored_pbr_intensity=4.0,
                    native_pose_active_and_colour_preserved=True,
                    measured_photometry=False,
                ),
            )
            manual.switch(key, original_switches[key])
        for name, old in physics.items():
            np.testing.assert_array_equal(getattr(m, name), old)
        after = np.empty_like(original)
        mujoco.mj_getState(m, d, after, signature)
        np.testing.assert_array_equal(after, original)
        # Some switchable native geometry starts transparent and is therefore
        # absent from the initial visible-scene export, e.g. TV colour bars.
        for key in manual.switches:
            manual.switch(key, True)
        hidden = [
            g
            for g in range(m.ngeom)
            if int(m.geom_matid[g]) in affected_materials
            and m.geom(g).name not in visual_names
            and m.geom_group[g] != 3
        ]
        overlay = None
        if hidden:
            builder = NativeGLTF(m, d, args.output / "overlay")
            for geom in hidden:
                builder.add_geom(geom)
            doc = copy.deepcopy(builder.doc)
            doc["buffers"] = [dict(uri="scene.bin", byteLength=len(builder.buffer))]
            for key in ("images", "textures", "materials", "accessors", "bufferViews"):
                if not doc.get(key):
                    doc.pop(key, None)
            if not doc.get("textures"):
                doc.pop("samplers", None)
                doc.pop("extensionsUsed", None)
            (args.output / "overlay/scene.bin").write_bytes(builder.buffer)
            (args.output / "overlay/scene.gltf").write_text(json.dumps(doc) + "\n")
            overlay = dict(
                path="overlay/scene.gltf",
                body_to_visual_body_ids={
                    str(identity): body_ids[m.body(identity).name] for identity in builder.bodies
                },
                geometries={
                    str(row["native_geom_id"]): dict(
                        name=m.geom(row["native_geom_id"]).name,
                        visual_native_geom_id=int(
                            robot.model.geom(m.geom(row["native_geom_id"]).name).id
                        ),
                    )
                    for row in builder.surface_records
                },
                native_local_positions_normals_and_uv_exported_without_decimation=True,
            )
        for key, value in original_switches.items():
            manual.switch(key, value)
        bindings = dict(
            schema="roboscenario-native-switch-visuals-v1",
            room=args.room,
            artifact_manifest_sha256=digest(ARTIFACT / "manifest.json"),
            manual_native_model_sha256=manual.identity,
            robot_native_model_sha256=robot.identity,
            switches=switches,
            overlay=overlay,
            switch_implementation_sha256=digest(
                Path(__file__).resolve().parents[1] / "src/roboscenario/domestic.py"
            ),
            native_switch_states_material_values_and_light_mounts_preserved=True,
            pbr_light_intensity_and_penumbra_authored=True,
            measured_photometry=False,
        )
        (args.output / "switches.json").write_text(json.dumps(bindings, indent=2) + "\n")
        shutil.copy2(__file__, args.output / Path(__file__).name)
        resources = {
            str(p.relative_to(args.output)): digest(p)
            for p in args.output.rglob("*")
            if p.is_file()
        }
        result = dict(
            passed=True,
            room=args.room,
            scene_sha256=manual.scene_identity["sha256"],
            manual_native_model_sha256=manual.identity,
            robot_native_model_sha256=robot.identity,
            artifact_manifest_sha256=bindings["artifact_manifest_sha256"],
            switches=list(switches),
            additional_native_geometries=len(hidden),
            native_physics_fields_and_integration_state_unchanged=True,
            original_native_switch_function_used=True,
            resources_sha256=resources,
            recording=False,
            generated_episodes=0,
            current_room_promoted=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(
            json.dumps(
                {
                    key: result[key]
                    for key in ("passed", "room", "switches", "additional_native_geometries")
                }
            )
        )
    except Exception as error:
        (args.output / "failure.json").write_text(
            json.dumps(dict(passed=False, error=repr(error)), indent=2) + "\n"
        )
        raise
    finally:
        if manual is not None:
            manual.close()
        if robot is not None:
            robot.close()


if __name__ == "__main__":
    main()
