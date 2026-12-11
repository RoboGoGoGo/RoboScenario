#!/usr/bin/env python3
"""Native heading-relative drive and mounted-camera check; no episodes."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from roboscenario.bedroom_current_materials import resolve_room
from roboscenario.material_robot_ik import robot_overlaps
from roboscenario.material_rover_control import CartesianMaterialRover


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    hashes = {}
    for name in (
        "material_rover_scene.py",
        "material_rover_control.py",
        "material_robot_ik.py",
        "material_collision_geometry.py",
    ):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    rover = CartesianMaterialRover(resolve_room())
    m, d = rover.model, rover.data
    for _ in range(10):
        rover.command()
    external = m.camera("overview").id
    front = m.camera("rover_front").id
    fixed = d.cam_xpos[external].copy()
    rows = []
    for drive in ((0, 0, 0.2), (0.12, 0, 0), (0, 0.12, 0), (-0.12, 0, 0)):
        start = d.xpos[rover.base].copy()
        basis = d.xmat[rover.base].reshape(3, 3).copy()
        yaw = float(d.qpos[m.joint("mobilebase0_joint_mobile_yaw").qposadr[0]])
        relative = basis.T @ (d.cam_xpos[front] - d.xpos[rover.base])
        collisions = []
        for _ in range(20):
            rover.command(drive=drive)
            assert rover.last_drive["accepted"], rover.last_drive
            collisions.extend(robot_overlaps(m, d, tolerance=0.003))
        for _ in range(8):
            rover.command()
        rover.mj.mj_forward(m, d)
        displacement = basis.T @ (d.xpos[rover.base] - start)
        yaw_delta = float(d.qpos[m.joint("mobilebase0_joint_mobile_yaw").qposadr[0]]) - yaw
        assert not collisions, collisions
        if drive[2]:
            assert 0.12 < yaw_delta < 0.25, yaw_delta
        elif drive[0]:
            assert 0.08 < displacement[0] * np.sign(drive[0]) < 0.15, displacement
        else:
            assert 0.08 < displacement[1] < 0.15, displacement
        np.testing.assert_array_equal(d.cam_xpos[external], fixed)
        np.testing.assert_allclose(
            d.xmat[rover.base].reshape(3, 3).T @ (d.cam_xpos[front] - d.xpos[rover.base]),
            relative,
            atol=0.001,
        )
        row = dict(
            drive=list(drive),
            displacement_base_frame_m=displacement.tolist(),
            yaw_change_rad=yaw_delta,
            collisions=collisions,
        )
        rows.append(row)
        print(json.dumps(row), flush=True)
        (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
    assert hashes == {
        name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
    }
    result = dict(
        passed=True,
        rows=rows,
        source_sha256=hashes,
        scene_sha256=rover.scene.lock()["scene_sha256"],
        native_warnings=d.warning.number.tolist(),
        no_external_forces=not d.xfrc_applied.any() and not d.qfrc_applied.any(),
        scope="Short heading-relative native base commands in an unobstructed region with actual guarded controller and mounted camera checks. Not full navigation, collision recovery, wheel dynamics or robot grasp qualification.",
        generated_episodes=0,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
