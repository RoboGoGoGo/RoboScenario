"""Optional native furnished-room material setup checks; no recorded episodes."""

import os
import unittest


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_LAUNDRY_PANDA_TESTS") == "1",
    "requires isolated native material profile",
)
class LaundryPandaMaterialTests(unittest.TestCase):
    def test_room_geometry_angles_unpinned_cloth_and_reset(self):
        import math

        import numpy as np

        from roboscenario.laundry_panda_cloth_scene import make_laundry_panda_cloth_scene

        scene = make_laundry_panda_cloth_scene()
        try:
            assert scene.mj.__version__ == "4.1.0"
            assert scene.model.ngeom > 900 and scene.model.nflexvert == 625
            assert np.all(scene.model.body_dofnum[scene.model.flex_vertbodyid] == 3)
            assert np.allclose(scene.model.joint("washer_hinge").range, [0, math.radians(105)])
            floor = scene.model.geom("room_floor").id
            assert (
                abs(scene.data.geom_xpos[floor, 2] + scene.model.geom_size[floor, 2] + 0.09) < 1e-9
            )
            assert abs(scene.model.body_subtreemass[scene.model.body("softener").id] - 0.24) < 1e-8
            q, v, cloth = (
                scene.data.qpos.copy(),
                scene.data.qvel.copy(),
                scene.data.flexvert_xpos.copy(),
            )
            frame = scene.command({"steps": 1})
            assert frame["mode"] == "laundry-cloth" and len(frame["wrist"]["image"]) > 1000
            assert frame["recording"] is False and frame["grip"]["phase"] == "idle"
            reset = scene.command({"action": "reset"})
            assert reset["time_s"] == 0
            assert np.array_equal(scene.data.qpos, q) and np.array_equal(scene.data.qvel, v)
            assert np.array_equal(scene.data.flexvert_xpos, cloth)
            assert not scene.data.xfrc_applied.any() and not scene.data.qfrc_applied.any()
        finally:
            scene.close()


if __name__ == "__main__":
    unittest.main()
