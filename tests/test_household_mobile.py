import os
from dataclasses import replace

import numpy as np
import pytest

from roboscenario.household_mobile_task import make_adapter, task_config


def test_mobile_task_rejects_mismatched_embodiment_before_native_start():
    config = task_config()
    with pytest.raises(ValueError, match="embodiment"):
        make_adapter(replace(config, robots=("Panda",)))


native = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="requires native robosuite runtime"
)


@native
def test_mobile_reset_reuses_physics_and_reseeds_target():
    env = make_adapter(task_config())
    try:
        first = env.reset(4101)
        first.validate(env.spec)
        model = env.env.sim.model._model
        q = int(model.joint("toy-train_free").qposadr[0])
        initial = env.env.sim.data._data.qpos.copy()
        native_env = env.env
        assert len(env.spec.action_low) == 12
        for _ in range(5):
            result = env.step(np.zeros(12))
            assert not result.success and result.diagnostics["household"]["physics_valid"]
        repeated = env.reset(4101)
        assert env.env is native_env
        assert np.array_equal(env.env.sim.data._data.qpos, initial)
        assert np.array_equal(repeated.state, first.state)
        env.reset(4111)
        assert not np.array_equal(env.env.sim.data._data.qpos[q : q + 2], initial[q : q + 2])
        assert env.env.household.place_ticks == 0
        assert not env.env.household.ever_transported
    finally:
        env.close()


@native
def test_mobile_nonfinite_action_does_not_step_physics():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        data = env.env.sim.data._data
        before = data.qpos.copy()
        action = np.zeros(12)
        action[0] = np.nan
        with pytest.raises(ValueError):
            env.step(action)
        assert data.time == 0.0
        assert np.array_equal(data.qpos, before)
    finally:
        env.close()


@native
def test_mobile_numerical_warning_invalidates_transition(monkeypatch):
    import mujoco

    env = make_adapter(task_config())
    try:
        env.reset(4101)
        step = env.env.step

        def warned(action):
            result = step(action)
            env.env.sim.data._data.warning[mujoco.mjtWarning.mjWARN_BADQVEL].number += 1
            return result

        monkeypatch.setattr(env.env, "step", warned)
        result = env.step(np.zeros(12))
        assert result.truncated and not result.success and not result.terminated
        assert not result.diagnostics["household"]["physics_valid"]
        with pytest.raises(RuntimeError, match="Reset"):
            env.step(np.zeros(12))
    finally:
        env.close()


@native
def test_mobile_assistance_is_rejected():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        env.env.sim.data._data.qfrc_applied[0] = 1.0
        with pytest.raises(RuntimeError, match="assistance"):
            env.step(np.zeros(12))
        assert env.ended
    finally:
        env.close()


@native
def test_mobile_driving_off_floor_is_a_valid_task_failure():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        robot = env.env.robots[0]
        action = robot.composite_controller.create_action_vector(
            {
                "right": np.zeros(6),
                "right_gripper": [-1.0],
                "base": [-0.6, -0.6, 0.0],
                "torso": [0.0],
                "base_mode": 0.0,
            }
        )
        for _ in range(30):
            result = env.step(action)
            if result.terminated:
                break
        assert result.terminated and not result.truncated and not result.success
        assert result.reward == -1.0
        assert result.diagnostics["household"]["physics_valid"]
        assert not result.diagnostics["household"]["task_valid"]
        # Object-state history must describe this transition, not the previous
        # control tick. Its final entry is the task-valid flag.
        assert result.observation.state[-1] == 0.0
    finally:
        env.close()


@native
def test_mobile_online_interface_preserves_contract_and_task_failure():
    from robogogogo.workbench.online_environment import OnlineEnvironment

    env = OnlineEnvironment(task_config().to_dict())
    try:
        first, _ = env.reset(seed=4101)
        assert env.observation_space.contains(first)
        assert env.action_space.shape == (12,)
        robot = env.native.env.robots[0]
        action = robot.composite_controller.create_action_vector(
            {
                "right": np.zeros(6),
                "right_gripper": [-1.0],
                "base": [-0.6, -0.6, 0.0],
                "torso": [0.0],
                "base_mode": 0.0,
            }
        )
        for _ in range(30):
            observation, reward, terminated, truncated, info = env.step(action)
            if terminated:
                break
        assert env.observation_space.contains(observation)
        assert terminated and not truncated and reward == -1.0
        assert not info["native_success"]
        assert info["diagnostics"]["household"]["physics_valid"]
        reset, _ = env.reset(seed=4101)
        assert np.array_equal(reset, first)
    finally:
        env.close()


@native
def test_mobile_online_interface_rejects_invalid_transition(monkeypatch):
    import mujoco
    from robogogogo.workbench.online_environment import OnlineEnvironment

    env = OnlineEnvironment(task_config().to_dict())
    try:
        env.reset(seed=4101)
        step = env.native.env.step

        def warned(action):
            result = step(action)
            env.native.env.sim.data._data.warning[mujoco.mjtWarning.mjWARN_BADQVEL].number += 1
            return result

        monkeypatch.setattr(env.native.env, "step", warned)
        with pytest.raises(RuntimeError, match="learner cannot use"):
            env.step(np.zeros(12))
        assert env.steps == 0
    finally:
        env.close()


@native
@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_RGB_TESTS") != "1", reason="requires native renderer"
)
def test_mobile_camera_hides_debug_sites_and_samples_at_four_hz():
    env = make_adapter(replace(task_config(cameras=("play",)), camera_size=(120, 160)))
    try:
        initial = env.reset(4101)
        assert initial.images["play"].shape == (120, 160, 3)
        assert initial.images["play"].dtype == np.uint8
        assert not np.any(env.env.sim._render_context_offscreen.vopt.sitegroup)
        action = np.zeros(12)
        action[-2] = -1.0  # Native Panda gripper's recorded composite part order.
        for tick in range(10):
            result = env.step(action)
            sample = result.diagnostics["household"]
            age = sample["time_s"] - sample["camera_sample_times_s"]["play_image"]
            assert -1e-9 <= age <= 0.25 + 1e-8
            if tick == 0:
                assert np.array_equal(result.observation.images["play"], initial.images["play"])
        assert result.diagnostics["household"]["camera_sample_counts"]["play_image"] == 3
    finally:
        env.close()
