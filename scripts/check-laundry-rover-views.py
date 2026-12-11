#!/usr/bin/env python3
"""Actual native front/wrist/scene cameras without executing-state mutation."""

import argparse
import base64
import json
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.laundry_model import VIEWS
from roboscenario.laundry_rover_release import implementation_hashes
from roboscenario.laundry_rover_view import LaundryRoverView


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--optics", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    factory, hashes = LaundryRoverView, implementation_hashes
    if args.optics:
        from roboscenario.rover_optical_view import OpticalLaundryView
        from roboscenario.rover_optics_release import implementation_hashes as optical_hashes

        factory, hashes = OpticalLaundryView, optical_hashes
    sources = hashes()
    view = factory()
    signature = mujoco.mjtState.mjSTATE_INTEGRATION

    def state():
        result = np.empty(mujoco.mj_stateSize(view.model, signature))
        mujoco.mj_getState(view.model, view.data, result, signature)
        return result

    rows = []
    try:
        before = state()
        frame = view.frame()
        initial_images = frame["cameras"]
        assert set(initial_images) == {"front", "wrist"}
        assert initial_images["front"]["image"] != initial_images["wrist"]["image"]
        for name, camera in initial_images.items():
            (args.output / (name + ".jpg")).write_bytes(base64.b64decode(camera["image"]))
        for name in VIEWS:
            frame = view.command({"view": name})
            assert set(frame["cameras"]) == {"scene", "wrist"}
            assert frame["camera_solver_caches_unchanged"]
            (args.output / (name + ".jpg")).write_bytes(base64.b64decode(frame["cameras"]["scene"]["image"]))
            np.testing.assert_array_equal(state(), before)
            rows.append(dict(view=name, native_time_s=frame["time_s"], camera_time_s=frame["camera_time_s"]))
        for direction in ("left", "right", "up", "down", "near", "far"):
            view.command({"camera": direction})
            np.testing.assert_array_equal(state(), before)
        frame = view.command({"primary_camera": "front"})
        assert frame["cameras"]["front"]["image"] == initial_images["front"]["image"]
        np.testing.assert_array_equal(state(), before)
        # Native camera positions follow their actual parent robot bodies.
        front, wrist = view.model.camera("rover_front"), view.model.camera("robot0_eye_in_hand")
        assert view.model.body(int(front.bodyid[0])).name == "rover_front_mount"
        wrist_body = int(wrist.bodyid[0])
        assert view.model.body(wrist_body).name == "robot0_right_hand"
        assert view.model.body(int(view.model.body_parentid[wrist_body])).name == "robot0_wrist_3_link"
        assert sources == hashes()
        result = dict(
            passed=True, implementation_sha256=sources,
            scene_sha256=frame["scene_identity"]["sha256"],
            native_model_sha256=frame["native_model_sha256"],
            executing_solver_caches_unchanged=True,
            cameras_are_native_robot_mounts=True,
            native_frustum_near_m=float(view.renderer.scene.camera[0].frustum_near),
            corrected_optics=args.optics,
            rows=rows, current_room_promoted=False, recording=False, generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        view.close()


if __name__ == "__main__":
    main()
