"""Analytic geometry, pixel orientation and execution isolation for RGB-D rooms."""

import hashlib
import json
import os
import sys

import numpy as np
import pytest

mujoco = pytest.importorskip("mujoco")

from roboscenario.room_observations import (  # noqa: E402
    RoomObservationRenderer,
    camera_calibration,
    integration_state,
    unproject,
)


def native_scene():
    model = mujoco.MjModel.from_xml_string("""<mujoco>
      <option gravity="0 0 0"/>
      <visual><map znear=".001" zfar="10"/></visual>
      <worldbody>
        <camera name="overhead" pos="0 0 2" fovy="60"/>
        <geom name="floor" type="box" size="4 4 .1" pos="0 0 -.1" rgba=".4 .4 .4 1"/>
        <body name="red-block" pos="-.5 0 .25">
          <joint name="slide" type="slide" axis="1 0 0"/>
          <geom name="red" type="box" size=".2 .3 .25" rgba=".95 .01 .01 1"/>
        </body>
      </worldbody><actuator><motor joint="slide"/></actuator></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return model, data


def test_camera_axes_and_metric_unprojection():
    model, data = native_scene()
    calibration = camera_calibration(model, data, "overhead", 80, 60)
    points = unproject(np.full((60, 80), 2.0), calibration)
    np.testing.assert_allclose(points[..., 2], 0, atol=1e-14)
    assert points[30, 0, 0] < points[30, -1, 0]
    assert points[0, 40, 1] > points[-1, 40, 1]
    with pytest.raises(ValueError, match="resolution"):
        unproject(np.ones((20, 20)), calibration)
    with pytest.raises(ValueError, match="named"):
        camera_calibration(model, data, "../camera", 80, 60)


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)
def test_same_rgb_and_geometry_rays_and_next_physics_trajectory():
    from roboscenario.native_snapshot import renderer_library

    sys.path.append(str(renderer_library()))
    model, data = native_scene()
    data.ctrl[0] = 0.2
    mujoco.mj_step(model, data, nstep=4)
    state_before = integration_state(model, data)
    baseline = mujoco.MjData(model)
    mujoco.mj_setState(model, baseline, state_before, mujoco.mjtState.mjSTATE_INTEGRATION)
    mujoco.mj_forward(model, baseline)
    renderer = RoomObservationRenderer(model, width=48, height=36)
    views, sampled, receipt = renderer.capture(data, ["overhead"], samples=4)
    np.testing.assert_array_equal(sampled, state_before)
    np.testing.assert_array_equal(integration_state(model, data), state_before)
    view = views["overhead"]
    body = model.body("red-block").id
    mask = view["body_id"] == body
    assert mask.sum() > 10
    rgb = view["rgb"].astype(float)
    assert np.median(rgb[mask, 0] - rgb[mask, 1]) > 50
    assert np.where(mask)[1].mean() < 24  # Neither renderer mirrors the camera.
    top = mask & (view["normals_world"][..., 2] > 0.99)
    np.testing.assert_allclose(view["depth_m"][top], 1.5, atol=1e-5)
    floor = view["geom_id"] == model.geom("floor").id
    points = unproject(view["depth_m"], view["calibration"])
    np.testing.assert_allclose(points[floor, 2], 0, atol=1e-5)
    np.testing.assert_allclose(view["normals_world"][floor], np.tile([0, 0, 1], (floor.sum(), 1)))
    assert receipt["native_integration_state_and_solver_caches_unchanged"]
    mujoco.mj_step(model, data, nstep=10)
    mujoco.mj_step(model, baseline, nstep=10)
    np.testing.assert_array_equal(
        integration_state(model, data), integration_state(model, baseline)
    )
    data.qpos[0] = 1
    mujoco.mj_forward(model, data)
    moved, _, _ = renderer.capture(data, ["overhead"], samples=2)
    moved_mask = moved["overhead"]["body_id"] == body
    assert np.where(moved_mask)[1].mean() > 24
    assert np.abs(moved["overhead"]["rgb"].astype(float) - rgb).mean() > 1


def test_reject_invalid_resolution_and_duplicate_cameras():
    model, data = native_scene()
    with pytest.raises(ValueError, match="dimensions"):
        RoomObservationRenderer(model, width=True)
    renderer = RoomObservationRenderer(model, width=32, height=24)
    with pytest.raises(ValueError, match="distinct"):
        renderer.capture(data, ["overhead", "overhead"])
    with pytest.raises(ValueError, match="samples"):
        renderer.capture(data, ["overhead"], samples=True)


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)
def test_checked_appearance_changes_materials_with_exact_source_uvs(tmp_path):
    from roboscenario.room_sensor_materials import RoomAppearance

    model, data = native_scene()
    positions = np.array(
        [[-4, -4, 0.1], [4, -4, 0.1], [4, 4, 0.1], [-4, -4, 0.1], [4, 4, 0.1], [-4, 4, 0.1]],
        dtype="<f4",
    )
    normals = np.tile([0.0, 0.0, 1.0], (6, 1)).astype("<f4")
    uv = positions[:, :2].copy() / 1.7
    attributes, blocks, binary = [], [], bytearray()
    for value in (positions, normals, uv):
        blocks.append(dict(buffer=0, byteOffset=len(binary), byteLength=value.nbytes))
        binary.extend(value.tobytes())
        attributes.append(
            dict(
                bufferView=len(blocks) - 1,
                componentType=5126,
                count=len(value),
                type="VEC" + str(value.shape[1]),
            )
        )
    document = dict(
        buffers=[dict(uri="scene.bin", byteLength=len(binary))],
        bufferViews=blocks,
        accessors=attributes,
        nodes=[dict(mesh=0)],
        meshes=[
            dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2), material=0)])
        ],
        materials=[
            dict(
                name="test green",
                doubleSided=True,
                pbrMetallicRoughness=dict(
                    baseColorFactor=[0.02, 0.8, 0.02, 1], metallicFactor=0, roughnessFactor=0.8
                ),
            )
        ],
    )
    (tmp_path / "scene.bin").write_bytes(binary)
    (tmp_path / "scene.gltf").write_text(json.dumps(document))
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            dict(
                surface_records=[],
                architectural_appearance=dict(authored=[dict(native_geom_id=0, node=0)]),
                files_sha256={
                    name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
                    for name in ("scene.bin", "scene.gltf")
                },
            )
        )
    )
    appearance = RoomAppearance(tmp_path)
    renderer = RoomObservationRenderer(model, width=48, height=36, appearance=appearance)
    views, _, receipt = renderer.capture(data, ["overhead"], samples=4)
    pixels = views["overhead"]["rgb"].astype(float)
    floor = views["overhead"]["geom_id"] == 0
    assert np.median(pixels[floor, 1] - pixels[floor, 0]) > 40
    params = renderer.tracer.parameters
    np.testing.assert_array_equal(
        np.array(params["shape_0.part_0.vertex_texcoords"]).reshape(-1, 2), uv
    )
    np.testing.assert_array_equal(
        np.array(params["shape_0.part_0.vertex_positions"]).reshape(-1, 3), positions
    )
    assert receipt["appearance"]["source_texture_resolution_preserved"]
    (tmp_path / "scene.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        RoomAppearance(tmp_path)


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)
def test_flexible_surfaces_keep_their_native_instance_ids():
    model = mujoco.MjModel.from_xml_string("""<mujoco><option gravity="0 0 0"/>
      <worldbody><camera name="overhead" pos="0 0 2" fovy="60"/>
      <geom name="floor" type="box" size="2 2 .1" pos="0 0 -.1"/>
      <flexcomp name="cloth" type="grid" dim="2" count="2 2 1" spacing=".8 .8 .1"
                pos="0 0 .5" mass=".04" radius=".002"/>
      <flexcomp name="cord" type="grid" dim="1" count="5 1 1" spacing=".12 .12 .12"
                pos="0 -.7 .5" mass=".01" radius=".03"/>
      </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    renderer = RoomObservationRenderer(model, width=48, height=48)
    observations, _, _ = renderer.capture(data, ["overhead"], samples=2)
    labels = observations["overhead"]["flex_id"]
    assert (labels == 0).sum() > 20
    assert (labels == 1).sum() > 4


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)
def test_native_cylinder_lid_is_a_solid_visual_surface():
    model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
      <camera name="overhead" pos="0 0 2"/>
      <geom name="floor" type="box" size="2 2 .1" pos="0 0 -.1"/>
      <geom name="lid" type="cylinder" size=".3 .25" pos="0 0 .25"/>
      </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    renderer = RoomObservationRenderer(model, width=32, height=32)
    observations, _, _ = renderer.capture(data, ["overhead"], samples=2)
    image = observations["overhead"]
    assert image["geom_id"][16, 16] == model.geom("lid").id
    assert image["depth_m"][16, 16] == pytest.approx(1.5, abs=1e-6)
    check = renderer.ray_consistency(image)
    assert check["same_geom_rays"] == check["sampled_rays"]
