import json
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.mobile_camera import HEIGHT, WIDTH, _calibration, _pose, capture
from roboscenario.mobile_trials import collect

pytest.importorskip("roboassets")
from roboscenario.asset_room import from_environment
from roboscenario.mobile import lanes


def test_translating_frame_positions_return_to_the_original_room():
    lane = next(lanes(from_environment("robot_cafe")))
    world = lane.room.world()
    initial = world.observe()
    cup = world.key("cup.body", "position")
    cup_r = world.key("cup.body", "rotation")
    robot = world.key("tray_service_robot.body", "position")
    motion, slip = np.array([0, 2, 0]), np.array([0, 0.04, 0])
    attempt = {
        "centers_m": [lane.robot.center + motion],
        "payload": {
            "items": {
                "cup": {
                    "position_m": [initial[cup] + slip],
                    "rotation": [initial[cup_r]],
                }
            }
        },
    }
    state, delta = _pose(world, lane, attempt, 0)
    np.testing.assert_allclose(delta, motion)
    np.testing.assert_allclose(state[cup], initial[cup] + motion + slip)
    np.testing.assert_allclose(state[robot], initial[robot] + motion)
    np.testing.assert_allclose(world.observe()[cup], initial[cup])


def test_camera_convention_matches_renderer_pixel_centers():
    rg = pytest.importorskip("robographics")
    camera = rg.Camera((2, 3, 4), (0, 0, 0), fovy=43)
    cal = _calibration(camera)
    point = np.array([0.2, 0.4, 0.2, 1])
    local = np.linalg.inv(cal["camera_to_world_cv"]) @ point
    u, v, _ = np.array(cal["K"]) @ local[:3] / local[2]
    clip = camera.matrix(WIDTH, HEIGHT) @ point
    expected = (clip[:2] / clip[3] * [1, -1] + 1) * [WIDTH / 2, HEIGHT / 2] - 0.5
    np.testing.assert_allclose([u, v], expected)


def test_export_separates_ids_and_includes_only_previous_controls(tmp_path, monkeypatch):
    rg = pytest.importorskip("robographics")
    batch, output = tmp_path / "batch", tmp_path / "output"
    controls = [[0.0, 0.0]] * 15
    report = collect(
        batch,
        room="robot_cafe",
        robot="tray_service_robot",
        goal="hold",
        actions=controls,
        tray_hz=100,
    )

    def frame(scene, cameras):
        shape = (len(cameras), HEIGHT, WIDTH)
        return SimpleNamespace(
            rgb=np.zeros((*shape, 3), dtype=np.uint8),
            depth=np.zeros(shape, dtype=np.float32),
            instance=np.zeros(shape, dtype=np.uint32),
        )

    monkeypatch.setattr(rg, "Renderer", lambda *a, **kw: SimpleNamespace(render_batch=frame))
    assert capture(batch, output)["samples"] == 3
    manifest = json.loads((output / "manifest.json").read_bytes())
    assert manifest["attempts_sha256"] == report["attempts_sha256"]
    frames = manifest["trials"][0]["frames"]
    assert [f["tick"] for f in frames] == [0, 10, 15]
    for entry, length in zip(frames, [0, 10, 5], strict=True):
        path = output / "observations" / entry["file"]
        assert sha256(path.read_bytes()).hexdigest() == entry["observation_sha256"]
        with np.load(path, allow_pickle=False) as inputs:
            assert set(inputs.files) == {"rgb", "depth_m", "previous_wheel_radians"}
            assert inputs["previous_wheel_radians"].shape == (length, 2)
            assert np.isnan(inputs["depth_m"]).all()
        with np.load(output / "evaluation" / entry["file"], allow_pickle=False) as labels:
            assert labels.files == ["instance"]
    with pytest.raises(FileExistsError):
        capture(batch, output)
