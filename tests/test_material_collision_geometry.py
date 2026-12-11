import mujoco
import numpy as np

from roboscenario.material_collision_geometry import flex_contact_name, update_collision_geometry


def test_position_only_collision_matches_full_forward_for_flex_contact():
    model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
    <body pos="0 0 .1"><joint name="probe" type="slide" axis="1 0 0"/><geom name="robot0_probe" type="sphere" size=".05" mass=".1"/></body>
    <flexcomp name="cloth" type="grid" dim="2" count="3 3 1" spacing=".04 .04 .04" pos="0 0 .12" mass=".01" radius=".005"><edge damping="1"/></flexcomp>
    </worldbody></mujoco>""")
    full, geometry = mujoco.MjData(model), mujoco.MjData(model)
    for shift in (0, 0.02, -0.015):
        full.qpos[0] = geometry.qpos[0] = shift
        mujoco.mj_forward(model, full)
        update_collision_geometry(model, geometry)
        assert full.ncon == geometry.ncon > 0
        for field in ("geom_xpos", "site_xpos", "flexvert_xpos"):
            np.testing.assert_array_equal(getattr(full, field), getattr(geometry, field))
        for first, second in zip(full.contact, geometry.contact):
            for field in ("geom", "flex", "dist", "pos", "frame"):
                np.testing.assert_array_equal(getattr(first, field), getattr(second, field))
    assert geometry.time == 0
    assert flex_contact_name(model, 0) == "flex:cloth"
    assert flex_contact_name(model, -1) == "unknown-contact"
