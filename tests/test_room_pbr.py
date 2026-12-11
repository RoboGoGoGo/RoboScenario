"""Optional native rendering parity; no generated episodes or saved images."""

import io
import os
import subprocess
import sys

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)


def test_cpu_denoiser_binary_pipe_round_trip():
    # The worker must serialize arrays through a non-seekable stdout pipe.
    stream = io.BytesIO()
    np.savez(stream, color=np.ones((8, 8, 3), dtype=np.float32))
    r = subprocess.run(
        [sys.executable, "-m", "roboscenario.render_denoise"],
        input=stream.getvalue(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        timeout=30,
    )
    image = np.load(io.BytesIO(r.stdout), allow_pickle=False)
    assert image.shape == (8, 8, 3) and np.isfinite(image).all()
    # A neural denoiser has boundary effects on an eight-pixel test image.
    assert abs(float(np.median(image)) - 1) < 0.05


def test_local_geometry_color_overrides_shared_material():
    import mujoco

    from roboscenario.room_pbr import RoomPathTracer

    model = mujoco.MjModel.from_xml_string("""<mujoco>
      <asset><material name="shared" rgba="0 0 1 1"/></asset>
      <worldbody>
        <geom name="inherited" type="sphere" size=".1" material="shared"/>
        <geom name="red" type="sphere" pos=".3 0 0" size=".1" material="shared" rgba="1 0 0 1"/>
        <geom name="green" type="sphere" pos="-.3 0 0" size=".1" material="shared" rgba="0 1 0 1"/>
      </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    tracer = RoomPathTracer(model, data, width=32, height=24)
    for name, expected in (
        ("inherited", [0, 0, 1, 1]),
        ("red", [1, 0, 0, 1]),
        ("green", [0, 1, 0, 1]),
    ):
        assert np.array_equal(tracer.rgba(model.geom(name).id), expected)
    assert len(tracer.materials) == 3


def test_renderer_tracks_native_geometry_without_advancing_physics():
    import mujoco

    from roboscenario.room_pbr import RoomPathTracer

    model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
      <camera name="overview" pos="0 -2 1" xyaxes="1 0 0 0 .447214 .894427"/>
      <geom type="plane" size="3 3 .1" rgba=".6 .6 .6 1"/>
      <body pos="0 0 .5"><joint type="slide" axis="1 0 0"/>
        <geom type="ellipsoid" size=".2 .15 .3" rgba=".8 .1 .05 1"/>
      </body></worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    tracer = RoomPathTracer(model, data, width=64, height=48)
    first = tracer.render(spp=4)
    data.qpos[0] = 0.6
    mujoco.mj_forward(model, data)
    before, clock = data.qpos.copy(), float(data.time)
    second = tracer.render(spp=4)
    assert first.shape == second.shape == (48, 64, 3)
    assert np.abs(first.astype(float) - second).mean() > 1
    assert np.array_equal(data.qpos, before) and float(data.time) == clock


def test_renderer_tracks_weighted_native_skin_without_advancing_physics():
    import mujoco

    from roboscenario.room_pbr import RoomPathTracer

    model = mujoco.MjModel.from_xml_string("""<mujoco>
      <option gravity="0 0 0"/>
      <worldbody><camera name="overview" pos="0 -2 1" xyaxes="1 0 0 0 .447214 .894427"/>
        <body name="left"><geom type="sphere" size=".01" rgba="0 0 0 0"/></body>
        <body name="right"><joint name="slide" type="slide" axis="1 0 0"/>
          <geom type="sphere" size=".01" mass="1" rgba="0 0 0 0"/></body>
      </worldbody>
      <actuator><motor joint="slide"/></actuator>
      <deformable><skin name="weighted" rgba=".8 .2 .1 1" inflate=".003"
        vertex="-.3 0 .3 .3 0 .3 .3 0 .9 -.3 0 .9"
        face="0 1 2 0 2 3" texcoord="0 0 1 0 1 1 0 1">
        <bone body="left" bindpos="0 0 0" bindquat="1 0 0 0" vertid="0 1 2 3" vertweight="1 .25 .25 1"/>
        <bone body="right" bindpos="0 0 0" bindquat="1 0 0 0" vertid="1 2" vertweight=".75 .75"/>
      </skin></deformable></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    tracer = RoomPathTracer(model, data, width=64, height=48)
    first = tracer.render(spp=4)
    data.ctrl[0] = 2
    mujoco.mj_step(model, data, nstep=200)
    mujoco.mj_forward(model, data)
    before, clock = data.qpos.copy(), float(data.time)
    second = tracer.render(spp=4)
    native = mujoco.MjvScene(model, maxgeom=1000)
    mujoco.mjv_updateScene(
        model,
        data,
        mujoco.MjvOption(),
        None,
        mujoco.MjvCamera(),
        mujoco.mjtCatBit.mjCAT_ALL,
        native,
    )
    np.testing.assert_array_equal(tracer.parameters["skin_0.vertex_positions"], native.skinvert)
    # Mitsuba normalizes the supplied float32 normals when updating the mesh.
    np.testing.assert_allclose(
        tracer.parameters["skin_0.vertex_normals"], native.skinnormal, rtol=0, atol=1e-7
    )
    np.testing.assert_array_equal(
        np.asarray(tracer.parameters["skin_0.faces"]).reshape(-1, 3), model.skin_face
    )
    np.testing.assert_array_equal(
        np.asarray(tracer.parameters["skin_0.vertex_texcoords"]).reshape(-1, 2), model.skin_texcoord
    )
    assert np.abs(first.astype(float) - second).mean() > 1
    np.testing.assert_array_equal(data.qpos, before)
    assert float(data.time) == clock


def test_native_bulb_switch_and_pose_update_without_physics_steps():
    import mujoco

    from roboscenario.room_pbr import RoomPathTracer

    model = mujoco.MjModel.from_xml_string("""<mujoco>
      <asset><material name="test_bulb_material" rgba="1 .8 .4 1" emission="0"/></asset>
      <worldbody><camera name="overview" pos="0 -2 1" xyaxes="1 0 0 0 .447214 .894427"/>
        <geom type="plane" size="3 3 .1" rgba=".4 .4 .4 1"/>
        <body pos="0 0 .5"><joint type="slide" axis="1 0 0"/>
          <geom name="bulb" type="sphere" size=".12" mass=".1" material="test_bulb_material"/>
        </body></worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    tracer = RoomPathTracer(model, data, width=64, height=48)
    off = tracer.render(spp=8)
    model.mat_emission[0] = 0.8
    on = tracer.render(spp=8)
    assert np.abs(on.astype(float) - off).mean() > 1
    data.qpos[0] = 0.4
    mujoco.mj_forward(model, data)
    before, clock = data.qpos.copy(), float(data.time)
    tracer.render(spp=4)
    key = f"bulb_{model.geom('bulb').id}.to_world"
    assert np.allclose(
        np.asarray(tracer.parameters[key].matrix)[:3, 3], data.geom_xpos[model.geom("bulb").id]
    )
    assert np.array_equal(data.qpos, before) and float(data.time) == clock
