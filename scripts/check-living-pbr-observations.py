#!/usr/bin/env python3
"""Check full-detail pose/JPEG/frustum alignment in the original living runtime."""

import argparse
import base64
import copy
import hashlib
import io
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.household_live import HouseholdRobotView
from roboscenario.living_pbr_view import PBRLivingView
from roboscenario.native_pose import NativePoseObserver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    view, renderer = None, None
    try:
        methods = ("physics_loop", "advance", "inside_floor", "step_controls", "_command", "command", "close")
        assert all(getattr(PBRLivingView, name) is getattr(HouseholdRobotView, name) for name in methods)
        view = PBRLivingView()
        renderer = mujoco.Renderer(view.model, height=512, width=768)
        scratch = mujoco.MjData(view.model)
        rows = []
        for target in ("front", "scene"):
            view.command(dict(primary_camera=target))
            deadline = time.monotonic()+45
            while True:
                with view.lock:
                    observation = copy.deepcopy(view.pbr_native_observation)
                    packet = copy.deepcopy(view.pbr_cached)
                    cameras = copy.deepcopy(view.cached_cameras)
                if target in cameras:
                    break
                if time.monotonic() >= deadline:
                    raise AssertionError("Native camera did not switch")
                time.sleep(.1)
            scratch.qpos[:] = observation["qpos"]
            scratch.qvel[:] = observation["qvel"]
            scratch.time = observation["time"]
            mujoco.mj_forward(view.model, scratch)
            observed = packet["pbr_pose"]
            assert observed["time_s"] == observation["time"]
            ids = observed["body_ids"]
            np.testing.assert_array_equal(observed["body_positions_m"], scratch.xpos[ids])
            np.testing.assert_array_equal(observed["body_quaternions_wxyz"], scratch.xquat[ids])
            for key, camera in ((target, observation["main_camera"]), ("wrist", "robot0_eye_in_hand")):
                renderer.update_scene(scratch, camera=camera, scene_option=view.options)
                stream = io.BytesIO()
                Image.fromarray(renderer.render().copy()).save(stream, format="JPEG", quality=90)
                assert base64.b64encode(stream.getvalue()).decode() == cameras[key]["image"]
                actual = mujoco.mjv_averageCamera(renderer.scene.camera[0], renderer.scene.camera[1])
                projection = packet["pbr_projections"]["wrist" if key == "wrist" else "main"]
                np.testing.assert_array_equal(projection["position_m"], actual.pos)
                np.testing.assert_allclose(-np.asarray(projection["rotation_matrix"])[:, 2], actual.forward, atol=5e-8)
                assert projection["frustum_m"]["top"] == actual.frustum_top
                assert projection["near_clip_m"] == actual.frustum_near
                assert projection["far_clip_m"] == actual.frustum_far
                (args.output/(target+"-"+key+".jpg")).write_bytes(stream.getvalue())
            rows.append(dict(primary_camera=target, sample_time_s=observation["time"],
                bodies=len(ids), native_images_bit_exact=True, native_frusta_match=True))
        with view.lock:
            signature = mujoco.mjtState.mjSTATE_INTEGRATION
            before = np.empty(mujoco.mj_stateSize(view.model, signature))
            mujoco.mj_getState(view.model, view.data, before, signature)
            caches = {name:getattr(view.data, name).copy() for name in ("qacc", "qacc_warmstart", "efc_force", "qfrc_constraint")}
            observer = NativePoseObserver(view.model, view.pbr_manifest)
            observer.snapshot(view.data)
            after = np.empty_like(before)
            mujoco.mj_getState(view.model, view.data, after, signature)
            np.testing.assert_array_equal(after, before)
            for name, expected in caches.items():
                np.testing.assert_array_equal(getattr(view.data, name), expected)
        sources = {}
        for name in ("living_pbr_view.py", "native_projection_331.py", "native_pose.py", "household_live.py"):
            path = Path(__file__).resolve().parents[1]/"src/roboscenario"/name
            shutil.copy2(path, args.output/name)
            sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        result = dict(passed=True, scene_sha256=view.scene_identity["sha256"],
            native_model_sha256=view.native_model_sha256, native_version=mujoco.__version__,
            pbr_identity=view.pbr_identity, source_sha256=sources, rows=rows,
            native_camera_images_bit_exact_at_matched_sample=True,
            body_poses_and_camera_frusta_match_same_native_sample=True,
            native_control_and_grasp_methods_inherited_unchanged=True,
            observer_preserves_executing_integration_state_and_solver_caches=True,
            asynchronous_wall_timing_trajectory_parity_qualified=False,
            current_room_promoted=False, recording=False, generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result), flush=True)
    except Exception as error:
        (args.output/"failure.json").write_text(json.dumps(dict(passed=False, error=repr(error)), indent=2)+"\n")
        raise
    finally:
        if renderer is not None:
            renderer.close()
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
