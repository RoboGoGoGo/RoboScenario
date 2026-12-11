import math
import os

import numpy as np
import pytest

from roboscenario.household_mobile_navigation import (
    PoseChecker,
    base_action,
    plan_base_route,
    wrap_angle,
)
from roboscenario.household_mobile_task import make_adapter, task_config

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="requires native robosuite runtime"
)


def test_native_margin_detects_positive_clearance_before_intersection():
    import mujoco

    model = mujoco.MjModel.from_xml_string(
        '<mujoco><worldbody><geom type="box" size=".1 .1 .1"/>'
        '<body pos=".205 0 0"><freejoint/><geom type="box" size=".1 .1 .1"/>'
        "</body></worldbody></mujoco>"
    )
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert data.ncon == 0
    model.geom_margin[1] = 0.01
    mujoco.mj_forward(model, data)
    assert data.ncon > 0
    assert data.contact[0].dist == pytest.approx(0.005, abs=1e-9)


def test_planar_pose_checks_use_scratch_world_transforms_and_preserve_live_state():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        model, data = env.env.sim.model._model, env.env.sim.data._data
        before = data.qpos.copy(), data.qvel.copy(), model.geom_margin.copy()
        checker = PoseChecker(env.env, attached=False)
        xy = data.site_xpos[checker.base_site, :2].copy()
        for index in range(8):
            point = np.r_[xy + [0.03 * index, -0.02 * index], 0.2 * index]
            checker.valid(point)
            assert np.allclose(checker.data.site_xpos[checker.base_site, :2], point[:2], atol=1e-10)
            rotation = checker.data.site_xmat[checker.base_site].reshape(3, 3)
            assert abs(wrap_angle(math.atan2(rotation[1, 0], rotation[0, 0]) - point[2])) < 1e-9
        assert not checker.valid([2.4, 0, 0])
        for old, current in zip(before, (data.qpos, data.qvel, model.geom_margin)):
            assert np.array_equal(old, current)
    finally:
        env.close()


def test_native_route_search_preserves_live_state():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        data = env.env.sim.data._data
        state = env.env.household
        position = data.site_xpos[state.base_site].copy()
        rotation = data.site_xmat[state.base_site].reshape(3, 3)
        heading = math.atan2(rotation[1, 0], rotation[0, 0])
        before = data.qpos.copy()
        plan = plan_base_route(env.env, [position[0] - 0.16, position[1], heading], attached=False)
        assert len(plan["route"]) >= 2
        assert plan["checked_poses"] > 0
        assert np.array_equal(data.qpos, before)
    finally:
        env.close()


def test_native_turn_compensates_noncentral_pivot_with_actuators():
    env = make_adapter(task_config())
    try:
        env.reset(4101)
        native = env.env
        data = native.sim.data._data
        site = native.household.base_site
        position = data.site_xpos[site, :2].copy()
        rotation = data.site_xmat[site].reshape(3, 3)
        heading = math.atan2(rotation[1, 0], rotation[0, 0])
        destination = np.r_[position, heading - math.pi / 8]
        max_drift = 0.0
        for _ in range(160):
            action = native.robots[0].composite_controller.create_action_vector(
                {
                    "right": np.zeros(6),
                    "right_gripper": [-1.0],
                    "base": base_action(native, destination),
                    "torso": [0.0],
                    "base_mode": 0.0,
                }
            )
            result = env.step(action)
            assert result.diagnostics["household"]["physics_valid"]
            assert result.diagnostics["household"]["task_valid"]
            max_drift = max(max_drift, float(np.linalg.norm(data.site_xpos[site, :2] - position)))
            rotation = data.site_xmat[site].reshape(3, 3)
            error = abs(wrap_angle(math.atan2(rotation[1, 0], rotation[0, 0]) - destination[2]))
            if error < 0.008 and np.linalg.norm(data.site_xpos[site, :2] - position) < 0.006:
                break
        assert error < 0.008
        assert max_drift < 0.02
    finally:
        env.close()
