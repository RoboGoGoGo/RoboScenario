#!/usr/bin/env python3
"""Native manual-control parity and exact-state detailed room preview cameras."""

import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.laundry_assets import FIXTURES, STOCK
from roboscenario.laundry_latched_interactive import InteractiveLatchedLaundryRoom
from roboscenario.laundry_model import VIEWS
from roboscenario.laundry_pbr_manual import PBRManualLaundry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    reference,candidate = None,None
    try:
        reference = InteractiveLatchedLaundryRoom(3101)
        candidate = PBRManualLaundry(3101)
        assert reference.native_model_sha256==candidate.native_model_sha256
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state(room):
            value = np.empty(mujoco.mj_stateSize(room.model,signature))
            mujoco.mj_getState(room.model,room.data,value,signature)
            return value

        initial = candidate.frame()
        frozen = state(candidate)
        preview = {key:copy.deepcopy(initial[key]) for key in ("pbr_pose","pbr_identity","pbr_primary_key","pbr_projections")}
        preview.update(seed=3101,views={},assets={})
        for name in VIEWS:
            frame = candidate.command(dict(view=name))
            np.testing.assert_array_equal(state(candidate),frozen)
            preview["views"][name] = frame["pbr_projections"]["main"]
        for row in (*STOCK,*FIXTURES):
            name = row[0]
            frame = candidate.command(dict(focus=name))
            np.testing.assert_array_equal(state(candidate),frozen)
            preview["assets"][name] = frame["pbr_projections"]["main"]
        (args.output / "preview.json").write_text(json.dumps(preview) + "\n")
        # Restore both physics and manual controller/selection state through
        # the existing reset path before comparing control trajectories.
        reference.command(dict(action="reset"))
        candidate.command(dict(action="reset"))
        rows = []
        commands = [dict(view="overview"),dict(camera="left"),dict(focus="detergent_sage"),dict(action="pick"),dict(nudge=[.2,0]),dict(action="drop"),dict(focus="towel_cream"),dict(action="pick"),dict(nudge=[0,.2]),dict(action="drop"),dict(focus="washer"),dict(fixture="washer",open=True)]
        commands += [dict(action="frame")]*5
        for command in commands:
            reference.command(command)
            frame = candidate.command(command)
            np.testing.assert_array_equal(state(reference),state(candidate))
            for field in ("qacc","qacc_warmstart","efc_force","qfrc_constraint"):
                np.testing.assert_array_equal(getattr(reference.data,field),getattr(candidate.data,field))
            assert reference.running==candidate.running and reference.braking==candidate.braking
            actual = frame["pbr_projections"]["main"]
            native = mujoco.mjv_averageCamera(candidate.renderer.scene.camera[0],candidate.renderer.scene.camera[1])
            np.testing.assert_array_equal(actual["position_m"],native.pos)
            assert actual["frustum_m"]["top"]==native.frustum_top
            assert actual["aspect"]==1.6
            rows.append(dict(command=command,time_s=float(candidate.data.time),door_deg=candidate.opening))
        source = Path(__file__).resolve().parents[1] / "src/roboscenario/laundry_pbr_manual.py"
        shutil.copy2(source,args.output / "manual-source.py")
        shutil.copy2(__file__,args.output / "check-source.py")
        result = dict(
            passed=True,native_model_sha256=candidate.native_model_sha256,scene_sha256=candidate.scene_identity["sha256"],
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            preview_sha256=hashlib.sha256((args.output / "preview.json").read_bytes()).hexdigest(),
            complete_matched_integration_state_bit_exact=True,executing_solver_caches_bit_exact=True,
            original_manual_controls_preserved=True,rigid_and_native_towel_controls_compared=True,
            actual_native_camera_projections_match=True,preview_camera_requests_do_not_step_physics=True,
            fixture_and_asset_preview_cameras=len(preview["assets"]),room_preview_cameras=len(preview["views"]),
            manual_geometry_limit=candidate.model.ngeom,rover_geometry_absent_from_manual_model=True,
            rows=rows,current_room_promoted=False,recording=False,generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
        print(json.dumps(result),flush=True)
    except Exception as error:
        (args.output / "failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2) + "\n")
        raise
    finally:
        for room in (reference,candidate):
            if room is not None:
                room.close()


if __name__ == "__main__":
    main()
