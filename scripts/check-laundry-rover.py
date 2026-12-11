#!/usr/bin/env python3
"""Native current-room/rover composition, actuator and local clearance checks."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.laundry_latched_scene import resolve_latched_room
from roboscenario.laundry_rover_control import LaundryRover
from roboscenario.material_collision_geometry import update_collision_geometry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    sources = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    names = (
        "laundry_rover_control.py", "material_rover_control.py", "material_rover_scene.py",
        "material_robot_ik.py", "material_collision_geometry.py", "laundry_latched_scene.py",
    )
    hashes = {}
    for name in names:
        hashes[name] = hashlib.sha256((sources / name).read_bytes()).hexdigest()
        shutil.copy2(sources / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    scene = resolve_latched_room()
    rover = LaundryRover(scene)
    model, data = rover.model, rover.data
    (args.output / "model.xml").write_text(rover.xml + "\n")
    original = mujoco.MjModel.from_xml_string(scene.xml)
    fields = {
        "body": ("body_mass", "body_inertia", "body_ipos", "body_iquat", "body_pos", "body_quat"),
        "geom": ("geom_type", "geom_pos", "geom_quat", "geom_size", "geom_friction", "geom_contype", "geom_conaffinity"),
        "joint": ("jnt_type", "jnt_pos", "jnt_axis", "jnt_range"),
    }
    counts = {}
    for kind, attributes in fields.items():
        count = getattr(original, {"body": "nbody", "geom": "ngeom", "joint": "njnt"}[kind])
        for field in attributes:
            np.testing.assert_array_equal(getattr(original, field), getattr(model, field)[:count])
        checked = 0
        for index in range(count):
            name = getattr(original, kind)(index).name
            if not name:
                continue
            target = getattr(model, kind)(name).id
            for field in attributes:
                np.testing.assert_array_equal(getattr(original, field)[index], getattr(model, field)[target])
            if kind == "joint":
                a, b = int(original.jnt_dofadr[index]), int(model.jnt_dofadr[target])
                count_dofs = 6 if original.jnt_type[index] == mujoco.mjtJoint.mjJNT_FREE else 1
                for field in ("dof_damping", "dof_armature", "dof_frictionloss"):
                    np.testing.assert_array_equal(getattr(original, field)[a:a+count_dofs], getattr(model, field)[b:b+count_dofs])
            checked += 1
        counts[kind] = checked
    for field in ("flex_elem", "flex_edge", "flex_radius", "flex_texcoord"):
        np.testing.assert_array_equal(getattr(original, field), getattr(model, field))
    for name in ("washer_door_lock", "dryer_door_lock"):
        a, b = original.equality(name).id, model.equality(name).id
        for field in ("eq_solref", "eq_solimp", "eq_active0"):
            np.testing.assert_array_equal(getattr(original, field)[a], getattr(model, field)[b])
    signature = mujoco.mjtState.mjSTATE_INTEGRATION

    def state():
        result = np.empty(mujoco.mj_stateSize(model, signature))
        mujoco.mj_getState(model, data, result, signature)
        return result

    initial = state()
    accepted = rover.plan_drive(np.array([0.1, 0, 0]), 0.05)
    assert rover.last_drive["accepted"], rover.last_drive
    assert np.linalg.norm(accepted[:2]) > 0
    np.testing.assert_array_equal(state(), initial)
    # Scratch-only boundary placements: the base origin can remain inside
    # while the offset/rotated chassis overhangs. The full box must be checked.
    drive_joints = [model.joint("mobilebase0_joint_mobile_" + axis) for axis in ("forward", "side", "yaw")]
    qids = [int(j.qposadr[0]) for j in drive_joints]
    boundary_cases = []
    for yaw in (0, np.pi / 2, np.pi / 4):
        scratch = mujoco.MjData(model)
        scratch.qpos[:] = data.qpos
        scratch.qpos[qids[2]] = yaw
        update_collision_geometry(model, scratch)
        corners = rover.footprint(scratch)
        low = data.geom_xpos[rover.floor, :2] - model.geom_size[rover.floor, :2] + 0.03
        high = data.geom_xpos[rover.floor, :2] + model.geom_size[rover.floor, :2] - 0.03
        base = scratch.xpos[rover.base, :2]
        assert np.all(corners >= low) and np.all(corners <= high)
        span, offset = corners.max(0)-corners.min(0), corners.mean(0)-base
        # Place only a scratch fixture near each edge, with the base origin
        # inside but the chassis crossing the support boundary.
        for axis in (0, 1):
            for side in (-1, 1):
                probe = mujoco.MjData(model)
                probe.qpos[:] = scratch.qpos
                update_collision_geometry(model, probe)
                target = probe.xpos[rover.base, :2].copy()
                target[axis] = low[axis] + 0.01 if side < 0 else high[axis] - 0.01
                translation = probe.xaxis[[j.id for j in drive_joints[:2]], :2].T
                probe.qpos[qids[:2]] += np.linalg.solve(translation, target - probe.xpos[rover.base, :2])
                update_collision_geometry(model, probe)
                assert np.all(probe.xpos[rover.base, :2] > low) and np.all(probe.xpos[rover.base, :2] < high)
                rover.data = probe
                try:
                    blocked = rover.plan_drive(np.zeros(3), 0.05)
                    assert not rover.last_drive["inside_floor"] and not rover.last_drive["accepted"]
                    np.testing.assert_array_equal(blocked, np.zeros(3))
                    boundary_cases.append(dict(yaw_rad=yaw, axis=axis, side=side, rejected=True, chassis_span_m=span.tolist(), base_to_chassis_center_m=offset.tolist()))
                finally:
                    rover.data = data
    np.testing.assert_array_equal(state(), initial)
    rows = []
    peak_force = np.zeros(model.nu)

    def command(**value):
        start = time.monotonic()
        rover.command(**value)
        peak_force[:] = np.maximum(peak_force, abs(data.actuator_force))
        rows.append(dict(command=value, native_time_s=float(data.time), wall_s=time.monotonic()-start, base_position_m=data.xpos[rover.base].tolist(), tool_position_m=data.site_xpos[rover.site].tolist(), warnings=data.warning.number.tolist(), last_drive=rover.last_drive, last_arm=rover.last_plan))
        (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
        print(json.dumps(dict(command=value, time_s=float(data.time), wall_s=rows[-1]["wall_s"])), flush=True)

    for _ in range(9):
        command()
    before = data.xpos[rover.base].copy()
    for _ in range(5):
        command(drive=(0.1, 0, 0))
    travelled = float(np.linalg.norm(data.xpos[rover.base, :2] - before[:2]))
    assert travelled > 0.005, travelled
    command()
    for _ in range(2):
        command(arm=(0, 0, 1, 0, 0, 0))
        assert rover.last_plan["accepted"], rover.last_plan
    opening = rover.finger_opening
    for _ in range(10):
        command(gripper=1)
    assert rover.finger_opening < opening - 0.01
    assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
    limited = model.actuator_forcelimited.astype(bool)
    assert np.all(peak_force[limited] <= np.abs(model.actuator_forcerange[limited]).max(1) + 1e-7)
    assert hashes == {name: hashlib.sha256((sources / name).read_bytes()).hexdigest() for name in hashes}
    result = dict(
        passed=True, source_sha256=hashes,
        scene_sha256=scene.lock()["scene_sha256"],
        native_model_sha256=hashlib.sha256(rover.xml.encode()).hexdigest(),
        named_room_field_parity=counts,
        original_textile_topology_and_latches_unchanged=True,
        native_drive_distance_m=travelled,
        peak_sampled_actuator_force=peak_force.tolist(),
        scratch_planning_preserves_executing_state=True,
        footprint_geometry_checks=boundary_cases,
        rows=rows, elapsed_wall_s=time.monotonic()-started,
        scope="Private native teleoperation and local chassis guard. No robot material grasp, automatic task, full navigation, wheel or tipping qualification.",
        current_room_promoted=False, generated_episodes=0, recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
