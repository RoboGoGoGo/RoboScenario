"""Optional current-native cloth rendering parity, without saved image data."""

import os
import unittest

import numpy as np


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_FLEX_RENDER_TESTS") == "1",
    "requires MuJoCo 4.1 and detail renderer",
)
class FlexRenderTests(unittest.TestCase):
    def test_element_materials_after_rod_keep_both_colors_and_follow_native_pose(self):
        import mujoco

        from roboscenario.room_pbr import RoomPathTracer, flex_material_groups

        model = mujoco.MjModel.from_xml_string("""<mujoco><option gravity="0 0 0"/>
          <asset><material name="red" rgba=".9 .02 .02 1"/>
                 <material name="blue" rgba=".02 .02 .9 1"/></asset>
          <worldbody><camera name="overview" pos="0 0 2" xyaxes="1 0 0 0 1 0"/>
            <flexcomp name="rod" type="grid" dim="1" count="5 1 1" spacing=".1 .1 .1"
                      pos="0 -.8 .3" mass=".01" radius=".01"/>
            <flexcomp name="cloth" type="grid" dim="2" count="2 2 1" spacing=".8 .8 .1"
                      pos="0 0 .5" mass=".04" radius=".002" material="red blue"/>
          </worldbody></mujoco>""")
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        groups = flex_material_groups(model, 1)
        assert [model.material(mid).name for mid, _ in groups] == ["red", "blue"]
        tracer = RoomPathTracer(model, data, width=96, height=96, circular_rods=True)
        assert len(tracer.flex_parts) == 2
        before, clock = data.qpos.copy(), float(data.time)
        first = tracer.render(spp=4)
        red = first[:, :, 0].astype(float) > 2 * first[:, :, 2]
        blue = first[:, :, 2].astype(float) > 2 * first[:, :, 0]
        assert red.sum() > 50 and blue.sum() > 50
        assert np.array_equal(data.qpos, before) and float(data.time) == clock
        bodies = model.flex_vertbodyid[model.flex_vertadr[1] :]
        data.qvel[model.body_dofadr[bodies]] = 1
        mujoco.mj_step(model, data, nstep=50)
        tracer.render(spp=1)
        for f, key, elements in tracer.flex_parts:
            expected, _ = tracer.flex_geometry(f, elements)
            np.testing.assert_array_equal(tracer.parameters[key + ".vertex_positions"], expected)

    def test_circular_rod_tracks_native_nodes_without_advancing_physics(self):
        import mujoco

        from roboscenario.room_pbr import RoomPathTracer

        model = mujoco.MjModel.from_xml_string("""<mujoco><option integrator="discrete" gravity="0 0 0"/>
          <worldbody><camera name="overview" pos="0 -2 1.5" xyaxes="1 0 0 0 .371391 .928477"/>
            <geom type="plane" size="3 3 .1"/>
            <flexcomp name="cord" type="grid" dim="1" count="9 1 1" spacing=".06 .06 .06"
              pos="0 0 .7" radius=".015" mass=".03" rgba=".1 .5 .2 1">
              <elasticity young="1e7"/><edge equality="true"/>
            </flexcomp></worldbody></mujoco>""")
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        tracer = RoomPathTracer(model, data, width=96, height=72, circular_rods=True)
        assert tracer.rods == [0] and not tracer.flexes
        first = tracer.render(spp=4)
        data.qvel[model.body_dofadr[model.flex_vertbodyid]] = 2
        mujoco.mj_step(model, data, nstep=50)
        coordinates, clock = data.qpos.copy(), float(data.time)
        second = tracer.render(spp=4)
        assert np.abs(first.astype(float) - second).mean() > 0.2
        assert np.array_equal(data.qpos, coordinates) and float(data.time) == clock

    def test_two_native_cloth_meshes_follow_physics_and_preserve_clock(self):
        import mujoco

        from roboscenario.room_pbr import RoomPathTracer

        flexes = []
        for name, n, x, material in (("left", 9, -0.3, "red"), ("right", 5, 0.3, "blue")):
            uv = " ".join(f"{i / (n - 1)} {j / (n - 1)}" for i in range(n) for j in range(n))
            flexes.append(f'''<flexcomp name="{name}" type="grid" dim="2" count="{n} {n} 1"
              spacing=".05 .05 .01" pos="{x} 0 .7" mass=".04" radius=".002" material="{material}" texcoord="{uv}">
              <edge equality="true"/><elasticity young="1e6" thickness=".001" elastic2d="bend"/>
              </flexcomp>''')
        model = mujoco.MjModel.from_xml_string(f"""<mujoco><option gravity="0 0 0"/>
          <asset><texture name="checker" type="2d" builtin="checker" width="32" height="32" rgb1="1 1 1" rgb2=".5 .5 .5"/>
            <material name="red" texture="checker" rgba=".8 .1 .1 1"/>
            <material name="blue" texture="checker" rgba=".1 .2 .8 1"/></asset>
          <worldbody><camera name="overview" pos="0 -2 1.5" xyaxes="1 0 0 0 .371391 .928477"/>
            <geom type="plane" size="3 3 .1" rgba=".6 .6 .6 1"/>
            {"".join(flexes)}
          </worldbody></mujoco>""")
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        tracer = RoomPathTracer(model, data, width=96, height=72)
        assert tracer.flexes == [0, 1]
        first = tracer.render(spp=4)
        bodies = model.flex_vertbodyid[: model.flex_vertnum[0]]
        data.qvel[model.body_dofadr[bodies]] = 2
        mujoco.mj_step(model, data, nstep=50)
        coordinates, velocity, clock = data.qpos.copy(), data.qvel.copy(), float(data.time)
        second = tracer.render(spp=4)
        assert first.shape == second.shape == (72, 96, 3)
        assert np.abs(first.astype(float) - second).mean() > 0.5
        assert np.array_equal(data.qpos, coordinates) and np.array_equal(data.qvel, velocity)
        assert float(data.time) == clock


if __name__ == "__main__":
    unittest.main()
