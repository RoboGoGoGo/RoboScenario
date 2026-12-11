"""Native camera attachment checks. No stepping, recording or datasets."""

import os

import numpy as np
import pytest


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="requires native robosuite runtime"
)
def test_front_camera_follows_base_and_wrist_camera_follows_hand():
    import mujoco

    from roboscenario.household_cameras import FRONT_CAMERA, install_front_camera
    from roboscenario.household_mobile_env import make_native

    env = make_native(
        asset="toy-car",
        seed=4101,
        load_model_on_init=False,
        has_renderer=False,
        has_offscreen_renderer=False,
        use_camera_obs=False,
    )
    env.set_xml_processor(install_front_camera)
    try:
        env.reset()
        model = env.sim.model._model
        data = mujoco.MjData(model)
        data.qpos[:] = env.sim.data._data.qpos
        mujoco.mj_forward(model, data)
        front = model.camera(FRONT_CAMERA).id
        wrist = model.camera("robot0_eye_in_hand").id
        mount = model.body("rover_front_mount").id
        base = model.body("mobilebase0_base").id
        assert model.cam_bodyid[front] == mount
        assert model.body_parentid[mount] == base
        assert model.body_mass[mount] == 0
        assert model.cam_bodyid[wrist] == model.body("robot0_right_hand").id

        # MuJoCo camera looks along local -Z; express it in the base frame.
        base_rotation = data.xmat[base].reshape(3, 3)
        direction = base_rotation.T @ -data.cam_xmat[front].reshape(3, 3)[:, 2]
        assert direction[0] > 0.8 and abs(direction[1]) < 1e-8 and direction[2] < -0.3
        local_position = base_rotation.T @ (data.cam_xpos[front] - data.xpos[base])
        front_before, wrist_before = data.cam_xpos[front].copy(), data.cam_xpos[wrist].copy()

        # Arm motion moves the wrist sensor while leaving the mast sensor fixed.
        joint = model.joint(env.robots[0].robot_model.joints[0])
        data.qpos[joint.qposadr[0]] += 0.2
        mujoco.mj_forward(model, data)
        np.testing.assert_allclose(data.cam_xpos[front], front_before, atol=1e-10)
        assert np.linalg.norm(data.cam_xpos[wrist] - wrist_before) > 0.01

        # Translation and yaw move the front sensor with the base's rigid mount.
        for name, delta in (("joint_mobile_forward", 0.1), ("joint_mobile_yaw", 0.3)):
            joint = model.joint("mobilebase0_" + name)
            data.qpos[joint.qposadr[0]] += delta
        mujoco.mj_forward(model, data)
        assert np.linalg.norm(data.cam_xpos[front] - front_before) > 0.05
        np.testing.assert_allclose(
            data.xmat[base].reshape(3, 3).T @ (data.cam_xpos[front] - data.xpos[base]),
            local_position,
            atol=1e-10,
        )
        np.testing.assert_allclose(
            data.xmat[base].reshape(3, 3).T @ -data.cam_xmat[front].reshape(3, 3)[:, 2],
            direction,
            atol=1e-10,
        )
    finally:
        env.close()
