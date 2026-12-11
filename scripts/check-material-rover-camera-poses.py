#!/usr/bin/env python3
"""Inspect native reset arm poses on scratch data; no robot episodes or pose assistance."""

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.bedroom_current_materials import resolve_room
from roboscenario.material_rover_scene import MaterialRover


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    rover = MaterialRover(resolve_room())
    model = rover.model
    data = mujoco.MjData(model)
    data.qpos[:] = rover.data.qpos
    qids = [
        q
        for actuator, q, dof, target in rover.arm
        if model.actuator(actuator).name.startswith("robot0_torq_")
    ]
    limits = [
        model.jnt_range[int(model.actuator_trnid[actuator, 0])]
        for actuator, q, dof, target in rover.arm
        if model.actuator(actuator).name.startswith("robot0_torq_")
    ]
    initial = data.qpos[qids].copy()
    candidates = [
        initial,
        [0, -1.57, 1.57, -1.57, -1.57, 0],
        [0, -2.1, 2.5, -1.9, -1.57, 0],
        [-0.47, -2.2, 2.7, -2.3, -1.59, -1.99],
        [-0.47, -1.45, 2.9, -2.5, -1.59, -1.99],
        [1.1, -2.1, 2.5, -1.9, -1.57, 0],
        [-1.1, -2.1, 2.5, -1.9, -1.57, 0],
    ]

    def robot(g):
        return g >= 0 and (model.geom(int(g)).name or "").startswith(
            ("robot0_", "gripper0_", "mobilebase0_", "rover_")
        )

    geoms = [g for g in range(model.ngeom) if robot(g)]
    option = mujoco.MjvOption()
    option.geomgroup[3] = 0
    option.sitegroup[:] = 0
    rows = []
    with mujoco.Renderer(model, width=576, height=384) as renderer:
        for index, q in enumerate(candidates):
            if not all(lo + 0.015 < value < hi - 0.015 for value, (lo, hi) in zip(q, limits)):
                continue
            data.qpos[:] = rover.data.qpos
            data.qpos[qids] = q
            mujoco.mj_forward(model, data)
            collisions = []
            for contact in data.contact:
                flags = [robot(g) for g in contact.geom]
                if any(flags) and contact.dist < -0.003:
                    collisions.append(
                        dict(
                            geoms=[
                                model.geom(int(g)).name if g >= 0 else "native flex"
                                for g in contact.geom
                            ],
                            overlap_m=-float(contact.dist),
                        )
                    )
            renderer.update_scene(data, camera="rover_front", scene_option=option)
            Image.fromarray(renderer.render()).save(args.output / f"pose-{index}.png")
            renderer.enable_segmentation_rendering()
            try:
                pixels = renderer.render()
                mask = np.isin(pixels[:, :, 0], geoms) & (
                    pixels[:, :, 1] == int(mujoco.mjtObj.mjOBJ_GEOM)
                )
                fraction = float(mask.mean())
            finally:
                renderer.disable_segmentation_rendering()
            rows.append(
                dict(
                    pose=index,
                    arm_qpos_rad=list(map(float, q)),
                    front_robot_occlusion_fraction=fraction,
                    collisions=collisions,
                    valid=not collisions,
                )
            )
    result = dict(
        passed=True,
        rows=rows,
        scope="Scratch reset-pose/camera inspection only. No pose edits to an executing robot and no accepted new reset pose or grasp qualification.",
        recording=False,
        generated_episodes=0,
    )
    (args.output / "diagnostic.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
