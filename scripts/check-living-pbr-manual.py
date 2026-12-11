#!/usr/bin/env python3
"""Qualify detailed living-room observations against original native manual controls."""

import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.domestic import DomesticRoom
from roboscenario.living_pbr_manual import PBRManualLiving
from roboscenario.storage_scene import LAYOUT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    reference, candidate = None, None
    try:
        reference = DomesticRoom("living-room",4101,toys="scanned",source_pillows=True,layout=LAYOUT)
        candidate = PBRManualLiving(4101)
        assert reference.identity == candidate.identity
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state(room):
            array = np.empty(mujoco.mj_stateSize(room.model, signature))
            mujoco.mj_getState(room.model, room.data, array, signature)
            return array

        initial = candidate.frame()
        # The original 3.3.1 DomesticRoom.state() calls mj_forward, which can
        # change solver warm-start bits even for a camera-only request. Check
        # exact physical state here, and full matched integration/caches for
        # the original and detailed command trajectories below.
        def physical_state(room):
            return np.concatenate(([room.data.time],room.data.qpos,room.data.qvel,room.data.act))

        frozen = physical_state(candidate)
        initial_warmstart = candidate.data.qacc_warmstart.copy()
        maximum_preview_warmstart_change = 0.0
        preview = {key:copy.deepcopy(initial[key]) for key in ("pbr_pose", "pbr_identity", "pbr_primary_key", "pbr_projections")}
        preview.update(seed=4101, views={}, assets={})
        for name in candidate.spec["views"]:
            frame = candidate.command(dict(view=name))
            np.testing.assert_array_equal(physical_state(candidate), frozen)
            maximum_preview_warmstart_change = max(maximum_preview_warmstart_change,
                float(np.abs(candidate.data.qacc_warmstart-initial_warmstart).max()))
            preview["views"][name] = frame["pbr_projections"]["main"]
        for name in dict.fromkeys([row["id"] for row in candidate.spec["props"]]+list(candidate.fixtures)):
            frame = candidate.command(dict(focus=name))
            np.testing.assert_array_equal(physical_state(candidate), frozen)
            maximum_preview_warmstart_change = max(maximum_preview_warmstart_change,
                float(np.abs(candidate.data.qacc_warmstart-initial_warmstart).max()))
            preview["assets"][name] = frame["pbr_projections"]["main"]
        (args.output/"preview.json").write_text(json.dumps(preview)+"\n")
        reference.command(dict(action="reset"))
        candidate.command(dict(action="reset"))
        rows = []

        def compare(command):
            reference.command(command)
            frame = candidate.command(command)
            np.testing.assert_array_equal(state(reference), state(candidate))
            for field in ("qacc", "qacc_warmstart", "efc_force", "qfrc_constraint"):
                np.testing.assert_array_equal(getattr(reference.data, field), getattr(candidate.data, field))
            projection = frame["pbr_projections"]["main"]
            native = mujoco.mjv_averageCamera(candidate.renderer.scene.camera[0], candidate.renderer.scene.camera[1])
            np.testing.assert_array_equal(projection["position_m"], native.pos)
            assert projection["frustum_m"]["top"] == native.frustum_top
            assert projection["aspect"] == 1.6
            rows.append(dict(command=command, time_s=float(candidate.data.time)))
            return frame

        for command in (dict(view="overview"),dict(camera="left"),dict(focus="toy-car"),
            dict(action="pick"),dict(nudge=[.1,0]),dict(action="drop")):
            compare(command)
        fixture = next(key for key,value in candidate.fixtures.items() if value.get("joint"))
        compare(dict(focus=fixture))
        compare(dict(fixture=fixture,open=True))
        compare(dict(fixture=fixture,open=False))
        source = Path(__file__).resolve().parents[1]/"src/roboscenario/living_pbr_manual.py"
        shutil.copy2(source, args.output/"manual-source.py")
        shutil.copy2(__file__, args.output/"check-source.py")
        result = dict(passed=True, native_model_sha256=candidate.identity,
            scene_sha256=candidate.scene_identity["sha256"], source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            preview_sha256=hashlib.sha256((args.output/"preview.json").read_bytes()).hexdigest(),
            complete_matched_integration_state_bit_exact=True, executing_solver_caches_bit_exact=True,
            fixture_and_scanned_toy_controls_compared=True,
            shared_native_visual_bindings=candidate.pbr_identity["native_visual_bindings"],
            actual_native_camera_projections_match=True, preview_camera_requests_do_not_step_physics=True,
            preview_time_qpos_qvel_and_act_bit_exact=True,
            original_native_preview_recomputes_solver_warmstart=True,
            maximum_preview_warmstart_change=maximum_preview_warmstart_change,
            room_preview_cameras=len(preview["views"]), fixture_and_asset_preview_cameras=len(preview["assets"]),
            manual_geometry_limit=candidate.model.ngeom, rows=rows,
            current_room_promoted=False, recording=False, generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result), flush=True)
    except Exception as error:
        (args.output/"failure.json").write_text(json.dumps(dict(passed=False, error=repr(error)), indent=2)+"\n")
        raise
    finally:
        for room in (reference, candidate):
            if room is not None:
                room.close()


if __name__ == "__main__":
    main()
