"""Native mesh proposals must include hidden contacts and preserve live state."""

import numpy as np
import pytest


def test_rotated_transparent_contact_mesh_and_gripper_clearance():
    mj = pytest.importorskip("mujoco")
    from roboscenario.mesh_grasp import mesh_contact_grasps

    model = mj.MjModel.from_xml_string("""<mujoco>
      <asset><mesh name="box"
        vertex="-.03 -.02 -.04  -.03 -.02 .04  -.03 .02 -.04  -.03 .02 .04
                 .03 -.02 -.04   .03 -.02 .04   .03 .02 -.04   .03 .02 .04"
        face="1 3 0  4 1 0  0 3 2  2 4 0  1 7 3  5 1 4
              5 7 1  3 7 2  6 4 2  2 7 6  6 5 4  7 5 6"/></asset>
      <worldbody><body name="scan" pos=".2 -.1 .4" quat=".92387953 0 0 .38268343">
        <freejoint/>
        <geom name="contact" type="mesh" mesh="box" group="3" rgba="0 0 0 0" mass=".2"/>
        <geom name="visual" type="sphere" size=".15" group="1" contype="0" conaffinity="0" mass="0"/>
      </body></worldbody></mujoco>""")
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    arrays = (
        data.qpos,
        data.qvel,
        data.ctrl,
        data.xfrc_applied,
        data.qfrc_applied,
        model.geom_rgba,
    )
    before = [array.copy() for array in arrays]
    candidates = mesh_contact_grasps(model, data, "scan", opening=0.08)
    assert candidates and len(candidates) <= 24
    contact = model.geom("contact").id
    for candidate in candidates:
        point = np.asarray(candidate["center_m"])
        assert 0.008 <= candidate["width_m"] <= 0.072
        assert candidate["contact_geoms"] == [contact, contact]
        assert 0.2 - 0.05 < point[0] < 0.2 + 0.05
        assert -0.1 - 0.05 < point[1] < -0.1 + 0.05
        assert 0.36 < point[2] < 0.44
        assert np.linalg.norm(candidate["closing_axis"]) == pytest.approx(1)
    assert not mesh_contact_grasps(model, data, "scan", opening=0.012)
    assert data.time == 0
    for expected, actual in zip(before, arrays):
        np.testing.assert_array_equal(actual, expected)
