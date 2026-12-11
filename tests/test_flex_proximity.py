"""Optional native IPC support-observation checks, without recordings."""

import os
import unittest

import numpy as np


@unittest.skipUnless(os.environ.get("ROBOSCENARIO_FLEX_TESTS") == "1", "requires MuJoCo 4.1")
class FlexProximityTests(unittest.TestCase):
    def test_native_ipc_empty_contact_list_is_not_unsupported_cloth(self):
        import mujoco

        from roboscenario.flex_proximity import near_static_geometry

        model = mujoco.MjModel.from_xml_string("""<mujoco>
          <option integrator="discrete"><flag ipc="enable"/></option>
          <worldbody><geom name="floor" type="plane" size="2 2 .1"/>
            <flexcomp name="cloth" type="grid" dim="2" count="3 3 1" spacing=".02 .02 .01"
              pos="0 0 .0025" radius=".0025" mass=".01">
              <edge equality="true"/><elasticity young="1e6" thickness=".001" elastic2d="bend"/>
            </flexcomp>
          </worldbody></mujoco>""")
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        assert not any(model.geom("floor").id in c.geom for c in data.contact)
        coordinates, clock = data.qpos.copy(), float(data.time)
        assert near_static_geometry(model, data, data.flexvert_xpos, margin=0.032) == ["floor"]
        assert (
            near_static_geometry(model, data, data.flexvert_xpos + [0, 0, 0.1], margin=0.032) == []
        )
        assert np.array_equal(data.qpos, coordinates) and float(data.time) == clock


if __name__ == "__main__":
    unittest.main()
