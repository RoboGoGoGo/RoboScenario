"""Native dynamics acceptance for holding assets with rotated principal axes."""

import numpy as np
import pytest


def test_inspection_hold_torque_uses_world_inertial_frame():
    mujoco = pytest.importorskip("mujoco")
    from roboscenario.laundry_hands import LaundryHands

    model = mujoco.MjModel.from_xml_string("""<mujoco>
      <option gravity="0 0 0"/>
      <worldbody><body name="asset"><freejoint/>
        <inertial mass="1" pos="0 0 0" diaginertia=".003 .005 .007"
                  quat=".9238795325112867 0 0 .3826834323650898"/>
        <geom type="box" size=".1 .15 .2" mass="0" contype="0" conaffinity="0"/>
      </body></worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    body = model.body("asset").id
    hand = LaundryHands.__new__(LaundryHands)
    hand.model, hand.data, hand.np = model, data, np
    angle = 0.1
    c, s = np.cos(angle), np.sin(angle)
    hand.rotation_target = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    torque = hand._torque(body, np.zeros(6))
    data.xfrc_applied[body, 3:] = torque
    mujoco.mj_forward(model, data)
    mujoco.mj_rnePostConstraint(model, data)
    acceleration = np.empty(6)
    mujoco.mj_objectAcceleration(model, data, mujoco.mjtObj.mjOBJ_BODY, body, acceleration, 0)
    # A pure Y orientation error must produce the requested pure Y angular
    # acceleration, even when the asset's principal inertia axes are rotated.
    np.testing.assert_allclose(acceleration[:3], [0, 120 * np.sin(angle), 0], atol=1e-9)
