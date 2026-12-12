"""Analytic reconstruction geometry, metric input and held-out pose inference."""

import json

import numpy as np
import pytest

from roboscenario.room_rgbd_capture import import_rgbd, read_capture, write_capture
from roboscenario.room_rgbd_fusion import DenseTSDF
from roboscenario.room_visual_localization import VisualLandmarkMap, pose_error


def plane_frame(name="plane", split="mapping", *, width=64, height=48, x=0):
    pose = np.diag([1.0, -1.0, -1.0, 1.0])
    pose[:3, 3] = [x, 0, 1]
    calibration = dict(
        width=width,
        height=height,
        K=[[50, 0, width / 2], [0, 50, height / 2], [0, 0, 1]],
        camera_to_world_cv=pose.tolist(),
        near_clip_m=0.005,
        far_clip_m=10.0,
        fovy_deg=51.282,
    )
    return dict(
        id=name,
        split=split,
        calibration=calibration,
        rgb=np.full((height, width, 3), [120, 180, 80], np.uint8),
        depth_m=np.ones((height, width), np.float32),
        static_mask=np.ones((height, width), bool),
    )


def test_tsdf_surface_is_metric_and_does_not_fill_unknown_space():
    frames = [plane_frame(), plane_frame("shifted", x=0.12)]
    volume = DenseTSDF.from_frames(frames, voxel_size=0.02)
    for frame in frames:
        volume.integrate(frame)
    mesh = volume.surface_mesh()
    boxes = volume.collision_boxes()
    assert len(mesh["faces"]) > 100
    np.testing.assert_allclose(mesh["vertices"][:, 2], 0, atol=2e-7)
    np.testing.assert_allclose(
        mesh["colors"], np.tile([120, 180, 80], (len(mesh["vertices"]), 1)), atol=1
    )
    assert len(boxes["centers_m"]) > 0
    assert boxes["occupied_voxels"] > len(boxes["centers_m"])
    assert not mesh["unknown_space_filled"]
    with pytest.raises(ValueError, match="once"):
        volume.integrate(frames[0])
    with pytest.raises(ValueError, match="mapping"):
        volume.integrate(plane_frame("query", split="heldout"))
    empty = DenseTSDF([0, 0, 0], [4, 4, 4], voxel_size=0.02)
    with pytest.raises(ValueError, match="zero crossing"):
        empty.surface_mesh()


def test_rgbd_import_requires_explicit_metric_scale_and_preserves_split(tmp_path):
    from PIL import Image

    frame = plane_frame()
    Image.fromarray(frame["rgb"]).save(tmp_path / "rgb.png")
    Image.fromarray(np.full((48, 64), 1000, np.uint16)).save(tmp_path / "depth.png")
    manifest = dict(
        schema="roboscenario-rgbd-import-v1",
        pose_units="metres",
        source="analytic test",
        frames=[
            dict(
                id="one",
                split="mapping",
                rgb="rgb.png",
                depth="depth.png",
                depth_units_per_metre=1000,
                **{k: frame["calibration"][k] for k in ("K", "camera_to_world_cv")},
            )
        ],
    )
    path = tmp_path / "input.json"
    path.write_text(json.dumps(manifest))
    import_rgbd(path, tmp_path / "capture")
    metadata, frames = read_capture(tmp_path / "capture", split="mapping")
    assert metadata["provenance"]["kind"] == "external-calibrated-rgbd"
    np.testing.assert_array_equal(frames[0]["depth_m"], 1)
    (tmp_path / "capture/one.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        read_capture(tmp_path / "capture")
    manifest["pose_units"] = "unknown"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="metric"):
        import_rgbd(path, tmp_path / "invalid")


def textured_plane(name, eye, texture, split):
    import cv2

    frame = plane_frame(name, split, width=256, height=192)
    pose = np.asarray(frame["calibration"]["camera_to_world_cv"])
    pose[:3, 3] = eye
    frame["calibration"]["camera_to_world_cv"] = pose.tolist()
    k = np.array([[180.0, 0, 128], [0, 180.0, 96], [0, 0, 1.0]])
    frame["calibration"]["K"] = k.tolist()
    y, x = np.mgrid[:192, :256]
    world_x = eye[0] + (x + 0.5 - 128) / 180 * eye[2]
    world_y = eye[1] - (y + 0.5 - 96) / 180 * eye[2]
    frame["rgb"] = cv2.remap(
        texture,
        (world_x * 180 + 512).astype(np.float32),
        (world_y * 180 + 512).astype(np.float32),
        cv2.INTER_LINEAR,
    )
    frame["depth_m"][:] = eye[2]
    return frame


def test_image_localization_uses_rgb_without_query_pose_or_depth(tmp_path):
    cv2 = pytest.importorskip("cv2")
    rng = np.random.default_rng(192)
    texture = rng.integers(170, 200, (1024, 1024, 3), dtype=np.uint8)
    for _ in range(700):
        center = tuple(map(int, rng.integers(15, 1009, 2)))
        color = tuple(map(int, rng.integers(0, 160, 3)))
        cv2.circle(texture, center, int(rng.integers(3, 14)), color, -1)
    texture = cv2.GaussianBlur(texture, (3, 3), 0.6)
    mapping = [
        textured_plane("map-a", [0, 0, 2], texture, "mapping"),
        textured_plane("map-b", [0.2, 0, 2], texture, "mapping"),
    ]
    query = textured_plane("query", [0.08, 0.12, 2.1], texture, "heldout")
    model = VisualLandmarkMap.from_frames(mapping)
    estimate = model.localize(query["rgb"], query["calibration"]["K"])
    assert estimate["localized"], estimate
    error = pose_error(estimate["camera_to_world_cv"], query["calibration"]["camera_to_world_cv"])
    assert error["translation_m"] < 0.02 and error["rotation_deg"] < 1, error
    assert not estimate["used_query_depth"] and not estimate["used_query_pose"]
    model.save(tmp_path / "map")
    restored = VisualLandmarkMap.load(tmp_path / "map")
    assert (
        restored.localize(np.zeros_like(query["rgb"]), query["calibration"]["K"])["localized"]
        is False
    )
    with pytest.raises(ValueError, match="mapping"):
        VisualLandmarkMap.from_frames([query])
    (tmp_path / "map/landmarks.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        VisualLandmarkMap.load(tmp_path / "map")


def test_capture_rejects_reflected_pose(tmp_path):
    frame = plane_frame()
    frame["calibration"]["camera_to_world_cv"][0][0] = -1
    with pytest.raises(ValueError, match="right-handed"):
        write_capture(tmp_path / "bad", [frame], provenance={})


def test_collision_union_preserves_concavity_and_unknown_space():
    volume = DenseTSDF([1, 2, 3], [8, 7, 6], voxel_size=0.02)
    expected = np.zeros(volume.shape, bool)
    expected[1:7, 1:3, 1:5] = True
    expected[1:3, 1:6, 1:5] = True
    volume.sdf[expected] = -0.1
    volume.weight[expected] = 1
    # Negative but unobserved space cannot become collision geometry.
    volume.sdf[6, 6, 5] = -0.1
    boxes = volume.collision_boxes()
    represented = np.zeros(volume.shape, np.int32)
    for a, b, c, d, e, f in boxes["grid_bounds"]:
        represented[a:b, c:d, e:f] += 1
    np.testing.assert_array_equal(represented, expected.astype(np.int32))
    assert boxes["occupied_voxels"] == expected.sum()


def test_surface_raycaster_has_metric_depth_and_barycentric_rgb():
    import sys

    from roboscenario.native_snapshot import renderer_library
    from roboscenario.room_reconstruction_mesh import SurfaceRaycaster, evaluate_surface

    sys.path.append(str(renderer_library()))
    pytest.importorskip("mitsuba")
    color = [120, 180, 80]
    mesh = dict(
        vertices=np.array([[-2, -2, 0], [2, -2, 0], [2, 2, 0], [-2, 2, 0]], float),
        faces=np.array([[0, 1, 2], [0, 2, 3]]),
        colors=np.tile(color, (4, 1)).astype(np.uint8),
    )
    frame = plane_frame(width=16, height=16)
    quality, rendered = evaluate_surface(SurfaceRaycaster(mesh), frame)
    assert quality["passed"] and quality["reconstructed_static_coverage"] == 1
    np.testing.assert_allclose(rendered["depth_m"], 1, atol=2e-7)
    np.testing.assert_array_equal(rendered["rgb"], np.tile(color, (16, 16, 1)))


def test_native_atlas_roundtrip_preserves_each_triangle_colour(tmp_path):
    """OBJ V conversion and native image orientation must agree through the renderer."""
    import sys

    mujoco = pytest.importorskip("mujoco")
    from roboscenario.native_snapshot import renderer_library
    from roboscenario.room_reconstruction_mesh import export_surface
    from roboscenario.room_reconstruction_native import verify_surface

    sys.path.append(str(renderer_library()))
    mi = pytest.importorskip("mitsuba")
    mi.set_variant("scalar_rgb")
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    colors = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 0]], np.uint8)
    folder = tmp_path / "surface"
    export_surface(
        folder,
        dict(
            vertices=vertices,
            faces=faces,
            colors=colors,
            voxel_size_m=0.03,
            truncation_m=0.12,
            mapping_frame_ids=["analytic"],
        ),
        dict(
            centers_m=np.empty((0, 3)),
            half_sizes_m=np.empty((0, 3)),
            grid_bounds=np.empty((0, 6)),
            occupied_voxels=0,
            method="analytic",
        ),
    )
    verify_surface(folder)
    model = mujoco.MjModel.from_xml_path(str(folder / "model.xml"))
    pixels = model.tex_data.reshape(model.tex_height[0], model.tex_width[0], 3)
    texture = mi.load_dict(dict(type="bitmap", bitmap=mi.Bitmap(pixels.copy()), raw=False))
    for index, face in enumerate(faces):
        sample = mi.SurfaceInteraction3f()
        sample.uv = model.mesh_texcoord[model.mesh_facetexcoord[index]].mean(0)
        np.testing.assert_allclose(
            np.array(texture.eval(sample)), colors[face].mean(0) / 255, atol=0.01
        )
    (folder / "surface.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        verify_surface(folder)


def test_campaign_requires_evidence_and_continues_after_a_room_failure(tmp_path, monkeypatch):
    from roboscenario.room_reconstruction_campaign import ROOMS, run_campaign

    calls = []

    def failed_stage(command, log, evidence, **kwargs):
        calls.append(command)
        return dict(passed=False, returncode=1)

    monkeypatch.setattr("roboscenario.room_reconstruction_campaign.stage_result", failed_stage)
    result = run_campaign(tmp_path / "campaign")
    assert result["completed"] and not result["passed"]
    assert len(calls) == 3 and [r["room"] for r in result["rooms"]] == list(ROOMS)
    assert all(not row["passed"] for row in result["rooms"])
    assert (tmp_path / "campaign/index.html").is_file()


def test_campaign_successful_exit_requires_passing_artifact(tmp_path):
    import sys

    from roboscenario.room_reconstruction_campaign import stage_result

    evidence = tmp_path / "result.json"
    command = [sys.executable, "-c", "pass"]
    result = stage_result(
        command, tmp_path / "run.log", evidence, cwd=tmp_path, predicate=lambda row: row["passed"]
    )
    assert not result["passed"] and result["returncode"] == 0
    evidence.write_text('{"passed":false}')
    result = stage_result(
        command, tmp_path / "run.log", evidence, cwd=tmp_path, predicate=lambda row: row["passed"]
    )
    assert not result["passed"]


def test_anonymous_native_geometry_export_names_preserve_physics_and_trajectory():
    mujoco = pytest.importorskip("mujoco")
    from roboscenario.room_observations import integration_state
    from roboscenario.room_reconstruction_native import name_source_geometry

    xml = """<mujoco><worldbody><geom type="box" size="2 2 .1" pos="0 0 -.1"/>
      <body pos="0 0 .3"><joint name="slide" type="slide" axis="1 0 0"/>
      <geom type="sphere" size=".1"/></body></worldbody><actuator><motor joint="slide"/></actuator></mujoco>"""
    source = mujoco.MjModel.from_xml_string(xml)
    _, named, count = name_source_geometry(xml, source)
    assert count == 2 and all(named.geom(i).name for i in range(named.ngeom))
    original_data, named_data = mujoco.MjData(source), mujoco.MjData(named)
    original_data.ctrl[:] = named_data.ctrl[:] = 0.2
    mujoco.mj_step(source, original_data, nstep=20)
    mujoco.mj_step(named, named_data, nstep=20)
    np.testing.assert_array_equal(
        integration_state(source, original_data), integration_state(named, named_data)
    )
