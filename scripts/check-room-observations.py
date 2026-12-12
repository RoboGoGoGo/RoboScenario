#!/usr/bin/env python3
"""Independent native step, ray and closed-loop sensor checks for one current room."""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.room_observation_export import write_observation_bundle
from roboscenario.room_observations import integration_state
from roboscenario.room_sensor_session import RoomSensors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    try:
        with RoomSensors(args.room, width=96, height=72, samples=4) as session:
            view = session.view
            model, data = view.model, view.data
            state = integration_state(model, data)
            baseline = copy.copy(data)
            before = session.observe()
            np.testing.assert_array_equal(state, integration_state(model, data))
            checks = {
                name: session.renderer.ray_consistency(value)
                for name, value in before["observations"].items()
            }
            for name, report in checks.items():
                assert report["sampled_rays"] >= 20, (name, report)
                assert report["same_geom_rays"] >= 0.90 * report["sampled_rays"], (name, report)
                assert report["maximum_same_geom_error_m"] < 0.001, (name, report)
            # Observation must preserve the subsequent native trajectory,
            # including contact/cloth/rod state, rather than only qpos/time.
            for _ in range(5):
                mujoco.mj_step(model, baseline)
                mujoco.mj_step(model, data)
                np.testing.assert_array_equal(
                    integration_state(model, data), integration_state(model, baseline)
                )
            time_before = float(data.time)
            control = (
                np.zeros(session.control_spec["shape"]).tolist()
                if args.room == "living-room"
                else dict(arm=[0, 0, 0.5, 0, 0, 0], steps=10)
            )
            after = session.step(control)
            assert float(data.time) > time_before
            assert all(np.isfinite(data.qpos)) and all(np.isfinite(data.qvel))
            for name, observation in after["observations"].items():
                assert observation["rgb"].shape == (72, 96, 3)
                assert np.isfinite(observation["depth_m"]).mean() > 0.5
                assert observation["calibration"]["name"] == name
            write_observation_bundle(
                args.output / "after-control",
                after["observations"],
                after["integration_state"],
                after["receipt"],
                room=args.room,
                scene_lock=view.scene.lock(),
                native_model_sha256=view.identity,
            )
            result = dict(
                passed=True,
                room=args.room,
                native_backend="mujoco-" + mujoco.__version__,
                native_model_sha256=view.identity,
                scene_sha256=view.scene.lock()["scene_sha256"],
                matched_five_step_native_trajectory_bit_exact=True,
                native_state_and_solver_caches_unchanged=True,
                closed_loop_control=control,
                control_spec=session.control_spec,
                time_before_control_s=time_before,
                time_after_control_s=float(data.time),
                ray_comparisons=checks,
                real_world_transfer_qualified=False,
                task_success_qualified=False,
                generated_episodes=0,
                implementation_sha256={
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (Path(__file__), Path(sys.modules[session.__module__].__file__))
                },
            )
            (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
            print(
                json.dumps(
                    {key: value for key, value in result.items() if key != "ray_comparisons"}
                )
            )
    except BaseException as error:
        (args.output / "failure.json").write_text(
            json.dumps(dict(passed=False, error=repr(error)), indent=2)
        )
        raise


if __name__ == "__main__":
    main()
