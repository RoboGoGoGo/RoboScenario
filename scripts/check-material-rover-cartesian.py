#!/usr/bin/env python3
"""Native Cartesian actuation and camera check; diagnostics only, no episodes."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.bedroom_current_materials import resolve_room
from roboscenario.material_robot_ik import robot_overlaps, rotation_error
from roboscenario.material_rover_control import CartesianMaterialRover


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    hashes = {}
    (args.output / "sources").mkdir()
    for name in (
        "material_rover_scene.py",
        "material_rover_control.py",
        "material_robot_ik.py",
        "material_collision_geometry.py",
    ):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    rover = CartesianMaterialRover(resolve_room())
    m, d, site = rover.model, rover.data, rover.site
    for _ in range(20):
        rover.command()
    rows = []
    for axis in range(6):
        for sign in (1, -1):
            start = d.site_xpos[site].copy()
            rotation = d.site_xmat[site].reshape(3, 3).copy()
            frame = d.xmat[rover.base].reshape(3, 3).copy()
            control = np.zeros(6)
            control[axis] = sign
            plans, collisions = [], []
            for _ in range(12):
                plans.append(rover.command(arm=control.tolist()))
                collisions.extend(robot_overlaps(m, d, tolerance=0.003))
            for _ in range(12):
                rover.command()
            mujoco.mj_forward(m, d)
            translation = frame.T @ (d.site_xpos[site] - start)
            angular = frame.T @ rotation_error(d.site_xmat[site].reshape(3, 3), rotation)
            component = float((translation if axis < 3 else angular)[axis % 3])
            row = dict(
                axis=axis,
                sign=sign,
                accepted_plans=sum(p["accepted"] for p in plans),
                translation_base_m=translation.tolist(),
                rotation_base_rad=angular.tolist(),
                requested_direction_component=component,
                collisions=collisions,
            )
            rows.append(row)
            (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
            print(json.dumps(row), flush=True)
            assert row["accepted_plans"] >= 10, plans[-1]
            assert component * sign > (0.015 if axis < 3 else 0.06), row
            assert not collisions, row
    for grip, expected in ((1, 0.0), (-1, 0.04)):
        for _ in range(32):
            rover.command(gripper=grip)
        for suffix, sign in (("1", 1), ("2", -1)):
            q = int(m.joint("gripper0_right_finger_joint" + suffix).qposadr[0])
            assert abs(d.qpos[q] - sign * expected) < 0.003
    assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
    assert not d.warning.number.any()
    with mujoco.Renderer(m, width=800, height=500) as renderer:
        option = mujoco.MjvOption()
        option.geomgroup[3] = 0
        option.sitegroup[:] = 0
        for camera in ("overview", "rover_front", "robot0_eye_in_hand"):
            renderer.update_scene(d, camera=camera, scene_option=option)
            Image.fromarray(renderer.render()).save(args.output / (camera + ".png"))
    result = dict(
        passed=True,
        rows=rows,
        source_sha256=hashes,
        no_external_forces=True,
        native_warnings=d.warning.number.tolist(),
        scope="Native actuator-driven Cartesian arm directions, finger opening/closing and mounted camera views in current material bedroom. Does not qualify robot grasping, collision recovery or full navigation.",
        current_room_promoted=False,
        generated_episodes=0,
        recording=False,
    )
    assert hashes == {n: hashlib.sha256((source / n).read_bytes()).hexdigest() for n in hashes}
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
