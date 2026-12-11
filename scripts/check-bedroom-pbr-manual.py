#!/usr/bin/env python3
"""Qualify detailed bedroom observations against original native manual controls."""

import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.bedroom_current_runtime import Bedroom
from roboscenario.bedroom_pbr_manual import PBRManualBedroom


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    reference, candidate = None, None
    try:
        reference, candidate = Bedroom(5101), PBRManualBedroom(5101)
        assert reference.identity == candidate.identity
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state(room):
            array = np.empty(mujoco.mj_stateSize(room.model, signature))
            mujoco.mj_getState(room.model, room.data, array, signature)
            return array

        initial = candidate.frame()
        frozen = state(candidate)
        preview = {key:copy.deepcopy(initial[key]) for key in ("pbr_pose", "pbr_identity", "pbr_primary_key", "pbr_projections")}
        preview.update(seed=5101, views={}, assets={})
        for name in candidate.spec["views"]:
            frame = candidate.command(dict(view=name))
            np.testing.assert_array_equal(state(candidate), frozen)
            preview["views"][name] = frame["pbr_projections"]["main"]
        for name in dict.fromkeys([row["id"] for row in candidate.spec["props"]]+list(candidate.fixtures)):
            frame = candidate.command(dict(focus=name))
            np.testing.assert_array_equal(state(candidate), frozen)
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

        for command in (dict(view="overview"), dict(camera="left"),
            dict(focus="bedroom-phone"), dict(action="pick"), dict(nudge=[.1, 0]), dict(action="drop"),
            dict(focus="wardrobe-left"), dict(fixture="wardrobe-left", open=True)):
            compare(command)
        for tick in range(150):
            frame = compare(dict(action="frame"))
            if not frame["fixture_motions"]:
                break
        else:
            raise AssertionError("Native wardrobe did not finish opening")
        for command in (dict(focus="wardrobe-linen"), dict(action="pick"), dict(nudge=[0, .1]), dict(action="drop")):
            compare(command)
        source = Path(__file__).resolve().parents[1]/"src/roboscenario/bedroom_pbr_manual.py"
        shutil.copy2(source, args.output/"manual-source.py")
        shutil.copy2(__file__, args.output/"check-source.py")
        result = dict(passed=True, native_model_sha256=candidate.identity,
            scene_sha256=candidate.scene_identity["sha256"], source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            preview_sha256=hashlib.sha256((args.output/"preview.json").read_bytes()).hexdigest(),
            complete_matched_integration_state_bit_exact=True, executing_solver_caches_bit_exact=True,
            fixture_and_native_linen_and_phone_controls_compared=True,
            actual_native_camera_projections_match=True, preview_camera_requests_do_not_step_physics=True,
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
