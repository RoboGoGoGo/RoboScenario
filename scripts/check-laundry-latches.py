#!/usr/bin/env python3
"""Whole-room latch integration, exact inactive parity and real native controls."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from roboscenario.laundry_latched_runtime import LatchedLaundryRoom
from roboscenario.laundry_runtime import LaundryRoom
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    hashes = {}
    for name in ("appliance_latch.py", "laundry_latched_scene.py", "laundry_latched_runtime.py"):
        path = ROOT / "src/roboscenario" / name
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copy2(path, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    original = LaundryRoom(3101)
    room = LatchedLaundryRoom(3101)
    try:
        for field in (
            "body_mass",
            "body_pos",
            "body_quat",
            "body_ipos",
            "body_iquat",
            "body_inertia",
            "geom_type",
            "geom_pos",
            "geom_quat",
            "geom_size",
            "geom_friction",
            "geom_solref",
            "geom_solimp",
            "geom_contype",
            "geom_conaffinity",
            "jnt_type",
            "jnt_range",
            "jnt_pos",
            "jnt_axis",
            "dof_armature",
            "dof_damping",
            "dof_frictionloss",
            "flex_elem",
            "flex_vert",
            "flex_texcoord",
            "flex_radius",
            "flex_matid",
        ):
            np.testing.assert_array_equal(
                getattr(room.model, field), getattr(original.model, field), err_msg=field
            )
        for _ in range(250):
            original.mj.mj_step(original.model, original.data)
            room.mj.mj_step(room.model, room.data)
        for field in ("qpos", "qvel", "flexvert_xpos", "qacc_warmstart"):
            np.testing.assert_array_equal(
                getattr(room.data, field), getattr(original.data, field), err_msg=field
            )
        assert room.model.neq == original.model.neq + 2
        rows = []

        def settle():
            steps = 0
            while room.motions:
                room.mj.mj_step(room.model, room.data, nstep=50)
                steps += 50
                assert steps < 20000

        for name in ("washer", "dryer"):
            assert not room.unqualified_contents(name), room.unqualified_contents(name)
            latch = room.latches[name]
            room.set_drum(name, True)
            maximum_opening = 0.0
            for _ in range(1400):
                room.data.qfrc_applied[latch.door_dof] = 14
                room.mj.mj_step(room.model, room.data)
                maximum_opening = max(maximum_opening, abs(float(room.data.qpos[latch.door_q])))
                assert not room.data.warning.number.any() and np.isfinite(room.data.qpos).all()
            assert maximum_opening < 0.01 and latch.engaged
            assert 1.5 < room.data.qvel[latch.drum_dof] < 2.1
            room.data.qfrc_applied[latch.door_dof] = 0
            room.set_drum(name, False)
            assert not latch.engaged and latch.stopped_steps >= 20
            room.go_door(True) if name == "washer" else room.move_fixture(name, True)
            settle()
            opened = float(room.data.qpos[latch.door_q])
            assert opened > 1.4
            try:
                room.set_drum(name, True)
            except ValueError:
                pass
            else:
                raise AssertionError("Open appliance door allowed the drive")
            room.go_door(False) if name == "washer" else room.move_fixture(name, False)
            settle()
            room.set_drum(name, True)
            room.mj.mj_step(room.model, room.data, nstep=250)
            assert latch.engaged
            room.set_drum(name, False)
            row = dict(
                appliance=name,
                peak_door_opening_under_14nm_rad=maximum_opening,
                opened_angle_rad=opened,
                native_latch_reengaged_after_closure=True,
                final_stable_stop_steps=latch.stopped_steps,
                state=room.state()["door_latches"][name],
            )
            rows.append(row)
            (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
            print(json.dumps(row), flush=True)
        assert hashes == {
            name: hashlib.sha256((ROOT / "src/roboscenario" / name).read_bytes()).hexdigest()
            for name in hashes
        }
        result = dict(
            passed=True,
            source_sha256=hashes,
            source_scene_sha256=original.scene_identity["sha256"],
            scene_sha256=room.scene_identity["sha256"],
            native_model_sha256=room.native_model_sha256,
            original_physical_fields_exact=True,
            inactive_latch_native_state_bit_exact_steps=250,
            rows=rows,
            native_warnings=room.data.warning.number.tolist(),
            scope="Exact parent assets and passive dynamics, paired inactive-constraint parity, bounded loaded spinning, physical door locking under 14 Nm, native braking, unlocking, reopening and relatching. No textile tumbling, wet operation or robot qualification.",
            current_room_promoted=False,
            recording=False,
            generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(dict(passed=True, scene_sha256=result["scene_sha256"])), flush=True)
    finally:
        original.close()
        room.close()


if __name__ == "__main__":
    main()
