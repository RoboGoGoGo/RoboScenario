"""Native regression checks for flex-aware robot planning."""

import mujoco
import numpy as np
import pytest

from roboscenario.material_robot_ik import robot_overlaps, rotation_increment, solve_cartesian


def test_flex_contact_does_not_alias_the_last_rigid_geom():
    model = mujoco.MjModel.from_xml_string("""<mujoco>
    <worldbody>
      <geom name="robot0_probe" type="sphere" size=".05" pos="0 0 .1"/>
      <geom name="unrelated_last_geom" type="sphere" size=".01" pos="2 2 2"/>
      <flexcomp name="cloth" type="grid" dim="2" count="3 3 1" spacing=".04 .04 .04" pos="0 0 .12" mass=".01" radius=".005"><edge damping="1"/></flexcomp>
    </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    rows = robot_overlaps(model, data)
    assert rows
    assert any("flex:cloth" in row["geoms"] for row in rows)
    assert not any("unrelated_last_geom" in row["geoms"] for row in rows)


def test_self_collision_is_rejected():
    model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
    <geom name="robot0_upper" type="sphere" size=".05"/>
    <body pos=".07 0 0"><joint type="slide"/><geom name="robot0_wrist" type="sphere" size=".05" mass=".1"/></body>
    </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert robot_overlaps(model, data)


def test_rotation_increment_stays_a_proper_rotation():
    rotation = rotation_increment([0.1, -0.2, 0.3])
    np.testing.assert_allclose(rotation.T @ rotation, np.eye(3), atol=1e-14)
    assert np.linalg.det(rotation) == pytest.approx(1)
    np.testing.assert_allclose(rotation_increment([0, 0, 0]), np.eye(3))


def test_cartesian_planner_does_not_mutate_executing_state_or_model():
    nested = '<site name="tool" pos=".12 .03 0"/>'
    axes = ("0 0 1", "0 1 0", "0 1 0", "1 0 0", "0 1 0", "0 0 1")
    for index in reversed(range(6)):
        nested = f'<body pos=".12 0 .05"><joint name="j{index}" axis="{axes[index]}" range="-170 170"/><geom type="sphere" size=".01" mass=".1" contype="0" conaffinity="0"/>{nested}</body>'
    model = mujoco.MjModel.from_xml_string("<mujoco><worldbody>" + nested + "</worldbody></mujoco>")
    data = mujoco.MjData(model)
    data.qpos[:] = [0.2, -0.4, 0.7, -0.2, 0.1, 0.1]
    mujoco.mj_forward(model, data)
    snapshot = data.qpos.copy(), data.qvel.copy(), model.body_pos.copy()
    target = data.site_xpos[0] + [0, 0, 0.003]
    result = solve_cartesian(
        model, data.qpos, [f"j{i}" for i in range(6)], 0, target, data.site_xmat[0].reshape(3, 3)
    )
    assert result["accepted"], result
    for actual, before in zip((data.qpos, data.qvel, model.body_pos), snapshot):
        np.testing.assert_array_equal(actual, before)
    assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
    with pytest.raises(ValueError, match="proper rotation"):
        solve_cartesian(model, data.qpos, [f"j{i}" for i in range(6)], 0, target, -np.eye(3))
