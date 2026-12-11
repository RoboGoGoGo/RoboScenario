#!/usr/bin/env python3
"""Native model/sensor parity and a short actuator-driven rover move; no episodes."""

import argparse
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.bedroom_textiles import resolve_candidate
from roboscenario.material_rover_scene import MaterialRover


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    scene = resolve_candidate()
    reference = mujoco.MjModel.from_xml_string(scene.xml)
    rover = MaterialRover(scene)
    model, data = rover.model, rover.data
    checks = {}
    for kind, count, fields in (
        ("body", reference.nbody, ("body_mass", "body_ipos", "body_iquat", "body_inertia")),
        (
            "geom",
            reference.ngeom,
            (
                "geom_type",
                "geom_size",
                "geom_pos",
                "geom_quat",
                "geom_friction",
                "geom_solref",
                "geom_solimp",
                "geom_contype",
                "geom_conaffinity",
            ),
        ),
        (
            "joint",
            reference.njnt,
            ("jnt_type", "jnt_range", "jnt_pos", "jnt_axis", "jnt_stiffness"),
        ),
    ):
        checked = 0
        for index in range(count):
            source = getattr(reference, kind)(index)
            if not source.name:
                continue
            target = getattr(model, kind)(source.name).id
            for field in fields:
                np.testing.assert_array_equal(
                    getattr(reference, field)[index],
                    getattr(model, field)[target],
                    err_msg=kind + ":" + source.name + ":" + field,
                )
            checked += 1
        checks[kind] = dict(named_items=checked, fields=list(fields), exact=True)
    assert reference.nflex == model.nflex == 2
    for field in ("flex_elem", "flex_texcoord", "flex_matid", "flex_radius", "flex_dim"):
        np.testing.assert_array_equal(getattr(reference, field), getattr(model, field))
    assert reference.opt.timestep == model.opt.timestep == 0.001
    assert reference.opt.integrator == model.opt.integrator
    base = model.body("mobilebase0_base").id
    front = model.camera("rover_front").id
    wrist = model.camera("robot0_eye_in_hand").id
    external = model.camera("overview").id
    assert model.body(int(model.cam_bodyid[front])).name == "rover_front_mount"
    assert int(model.body_parentid[model.cam_bodyid[front]]) == base
    assert model.body(int(model.cam_bodyid[wrist])).name.startswith(("robot0_", "gripper0_"))
    assert int(model.cam_bodyid[external]) == 0
    start_base = data.xpos[base].copy()
    start_front, start_external = data.cam_xpos[front].copy(), data.cam_xpos[external].copy()
    collisions = []
    for tick in range(40):
        rover.step((0.12, 0, 0) if tick < 20 else (0, 0, 0), steps=50)
        for contact in data.contact:
            if min(contact.geom) < 0 or contact.dist >= -0.003:
                continue
            names = [model.geom(int(g)).name or "" for g in contact.geom]
            robot = [
                name.startswith(("robot0_", "gripper0_", "mobilebase0_", "rover_"))
                for name in names
            ]
            if sum(robot) == 1 and "floor" not in names:
                collisions.append(dict(geoms=names, overlap_m=-float(contact.dist)))
    mujoco.mj_forward(model, data)
    distance = float(np.linalg.norm(data.xpos[base] - start_base))
    assert 0.08 < distance < 0.2, distance
    np.testing.assert_allclose(
        data.cam_xpos[front] - start_front, data.xpos[base] - start_base, atol=0.002
    )
    np.testing.assert_array_equal(data.cam_xpos[external], start_external)
    assert not collisions, collisions
    if args.render:
        with mujoco.Renderer(model, width=960, height=600) as renderer:
            option = mujoco.MjvOption()
            option.geomgroup[3] = 0
            option.sitegroup[:] = 0
            for camera in ("overview", "rover_front", "robot0_eye_in_hand"):
                renderer.update_scene(data, camera=camera, scene_option=option)
                Image.fromarray(renderer.render()).save(args.output / (camera + ".png"))
    result = dict(
        passed=True,
        source_scene_sha256=scene.lock()["scene_sha256"],
        room_native_sha256=hashlib.sha256(scene.xml.encode()).hexdigest(),
        composed_native_sha256=hashlib.sha256(rover.xml.encode()).hexdigest(),
        exact_room_fields=checks,
        unchanged_room_flexes=True,
        actuator_driven_base_displacement_m=distance,
        cameras=dict(front="rover_front", wrist="robot0_eye_in_hand", external="overview"),
        front_mount_moves_with_base=True,
        external_camera_fixed=True,
        excessive_robot_room_overlap=collisions,
        no_external_forces=True,
        native_warnings=[int(w.number) for w in data.warning],
        robot_material_grasp_qualified=False,
        current_room_promoted=False,
        scope="Private native bedroom/rover composition, exact named room physical fields and a short unobstructed base move. Does not qualify full navigation, articulated furniture operation, cloth or phone grasping.",
        generated_episodes=0,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(dict(passed=True, base_displacement_m=distance, output=str(args.output))),
        flush=True,
    )


if __name__ == "__main__":
    main()
