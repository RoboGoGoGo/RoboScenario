"""Optional native exported-model/reset checks; no robot recordings."""

import os
import unittest

import numpy as np


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_PANDA_TESTS") == "1", "requires native material robot profile"
)
class PandaMaterialTests(unittest.TestCase):
    def test_full_robot_unpinned_cloth_step_and_reset(self):
        from roboscenario.panda_cloth_scene import PandaClothScene
        from roboscenario.panda_material_profile import make_panda_cloth_scene

        scene = make_panda_cloth_scene()
        try:
            assert scene.mj.__version__ == "4.1.0"
            assert scene.contact_mode == "ipc"
            assert scene.model.opt.timestep == 0.001
            assert scene.model.nmesh > 40
            assert scene.model.mesh_facenum.sum() > 10000
            assert scene.model.nflexvert == 625
            assert np.all(scene.model.body_dofnum[scene.model.flex_vertbodyid] == 3)
            assert not np.any(scene.model.eq_type == int(scene.mj.mjtEq.mjEQ_WELD))
            scene.checker.observe(scene.data)
            assert scene.checker.valid(scene.data.qpos[scene.qi])
            initial_cloth = scene.data.flexvert_xpos.copy()
            ready = scene.ready_joints.copy()
            frame = scene.command({"steps": 1})
            assert frame["recording"] is False and len(frame["image"]) > 1000
            assert len(frame["wrist"]["image"]) > 1000
            assert frame["wrist"]["camera"] == "robot0_eye_in_hand"
            assert frame["wrist"]["body"] != "world"
            assert frame["grip"]["phase"] == "idle"
            assert abs(frame["time_s"] - 0.01) < 1e-10
            assert not np.any(scene.data.xfrc_applied) and not np.any(scene.data.qfrc_applied)
            scene.finger_targets[:] = 0
            scene.advance(10)
            force = scene.data.actuator_force[scene.finger_motors]
            assert force[0] < -0.7 and force[1] > 0.7
            assert np.max(abs(force)) < 0.81  # Closing force ramps from rest over 100 ms.
            assert scene.data.qpos[scene.finger_qpos[0]] < 0.04
            assert scene.data.qpos[scene.finger_qpos[1]] > -0.04
            reset = scene.command({"action": "reset"})
            assert reset["time_s"] == 0
            assert np.array_equal(scene.data.qpos[scene.qi], ready)
            assert np.allclose(scene.data.flexvert_xpos, initial_cloth)
            assert np.all(scene.vdes == 0)
            assert np.allclose(scene.finger_targets, [0.04, -0.04])
            assert np.all(scene.data.ctrl[scene.finger_motors] == 0)
            # A fresh paired control must begin at exactly the same state.
            # Solving IK again can choose another redundant arm configuration.
            control = PandaClothScene(
                initial_joints=ready,
                pad_profile=scene.pad_profile,
                contact_mode=scene.contact_mode,
                substep=scene.integration_step,
            )
            try:
                assert control.data.time == 0
                for name in ("qpos", "qvel", "ctrl"):
                    assert np.array_equal(getattr(control.data, name), getattr(scene.data, name))
                assert np.array_equal(control.data.flexvert_xpos, scene.data.flexvert_xpos)
            finally:
                control.close()
        finally:
            scene.close()


if __name__ == "__main__":
    unittest.main()
