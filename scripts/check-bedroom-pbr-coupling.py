#!/usr/bin/env python3
"""Compare staged renderer observations against the current native bedroom worker."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.bedroom_pbr_view import PBRBedroomView
from roboscenario.material_rover_view import MaterialRoverView


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    reference,candidate = None,None
    try:
        reference = MaterialRoverView(current=True)
        candidate = PBRBedroomView()
        assert reference.identity == candidate.identity
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state(view):
            value = np.empty(mujoco.mj_stateSize(view.model,signature))
            mujoco.mj_getState(view.model,view.data,value,signature)
            return value

        rows = []
        commands = [{"action":"frame"},{"primary_camera":"scene"},{"camera":"left"},{"view":"wardrobe"},{"primary_camera":"front"}]
        commands += [dict(drive=[0,0,0],arm=[0,0,1,0,0,0],gripper=-1)]*3
        commands += [dict(drive=[1,0,0],arm=[0,0,0,0,0,0],gripper=1)]*2
        for command in commands:
            a = reference.command(command)
            started = time.monotonic()
            b = candidate.command(command)
            elapsed = time.monotonic()-started
            np.testing.assert_array_equal(state(reference),state(candidate))
            for field in ("qacc","qacc_warmstart","efc_force","qfrc_constraint"):
                np.testing.assert_array_equal(getattr(reference.data,field),getattr(candidate.data,field))
            assert a["cameras"]==b["cameras"]
            assert b["pbr_pose"]["snapshot_preserves_executing_state"]
            expected = mujoco.mjv_averageCamera(candidate.renderer.scene.camera[0],candidate.renderer.scene.camera[1])
            actual = b["pbr_projections"]["wrist"]
            np.testing.assert_array_equal(actual["position_m"],expected.pos)
            np.testing.assert_allclose(-np.asarray(actual["rotation_matrix"])[:,2],expected.forward,atol=5e-8)
            assert actual["near_clip_m"]==expected.frustum_near and actual["far_clip_m"]==expected.frustum_far
            for key in ("top","bottom"):
                assert actual["frustum_m"][key]==getattr(expected,"frustum_"+key)
            # Repeat projection generation for the actual current Scene/orbit
            # and compare to the native renderer, without touching executing data.
            camera = "rover_front" if candidate.primary_camera=="front" else candidate.orbit or candidate.scene_camera
            key = "front" if candidate.primary_camera=="front" else "scene"
            candidate.renderer.update_scene(candidate.pbr_pose.observer,camera=camera,scene_option=candidate.options)
            native = mujoco.mjv_averageCamera(candidate.renderer.scene.camera[0],candidate.renderer.scene.camera[1])
            np.testing.assert_array_equal(b["pbr_projections"][key]["position_m"],native.pos)
            assert b["pbr_projections"][key]["frustum_m"]["top"]==native.frustum_top
            np.testing.assert_array_equal(state(reference),state(candidate))
            rows.append(dict(command=command,time_s=b["time_s"],candidate_command_wall_s=elapsed,pose_bytes=len(json.dumps(b["pbr_pose"]).encode())))
        sources = {}
        for name in ("bedroom_pbr_view.py","native_pose.py","native_projection.py"):
            source = Path(__file__).resolve().parents[1] / "src/roboscenario" / name
            shutil.copy2(source,args.output / name)
            sources[name] = hashlib.sha256(source.read_bytes()).hexdigest()
        shutil.copy2(__file__,args.output / "check-source.py")
        result = dict(
            passed=True,native_model_sha256=candidate.identity,scene_sha256=candidate.scene.lock()["scene_sha256"],
            complete_matched_integration_state_bit_exact=True,executing_solver_caches_bit_exact=True,
            original_native_camera_images_bit_exact=True,actual_native_fixed_and_orbit_projections_match=True,
            source_sha256=sources,pbr_identity=b["pbr_identity"],rows=rows,
            current_room_promoted=False,recording=False,generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result,indent=2) + "\n")
        print(json.dumps(result),flush=True)
    except Exception as error:
        (args.output / "failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2) + "\n")
        raise
    finally:
        for view in (reference,candidate):
            if view is not None:
                view.close()


if __name__ == "__main__":
    main()
