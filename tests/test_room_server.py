"""Server image delivery keeps room controllers, geometry and camera state local."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.room_camera import validate_camera
from roboscenario.room_server_runtime import camera_pose, thin_frame
from roboscenario.room_server_web import (
    ServerRobotSession,
    server_room_html,
    server_rooms_enabled,
    wrap_server_camera_controls,
    wrap_server_launcher,
)


def projection():
    forward = np.array([0, 1, -0.5])
    forward /= np.linalg.norm(forward)
    right = np.array([1, 0, 0])
    up = np.cross(right, forward)
    return dict(
        position_m=[0, -3, 2],
        rotation_matrix=np.column_stack((right, up, -forward)).tolist(),
        frustum_m=dict(top=0.04, bottom=-0.04),
        near_clip_m=0.1,
    )


def test_native_frame_becomes_images_and_small_camera_without_scene_data():
    source = dict(
        image="jpeg",
        time_s=1.0,
        session="same",
        pin=dict(x=0.2, y=0.4),
        pbr_pose=dict(large_geometry=[1] * 10000),
        pbr_projections=dict(main=projection()),
        pbr_identity=dict(artifact_manifest_sha256="checked"),
    )
    value = thin_frame(source, room="bedroom", mode="manual", backend="osmesa")
    assert value["image"] == "jpeg" and value["pin"] == source["pin"]
    assert value["session"] == "same" and value["time_s"] == source["time_s"]
    assert not any(key.startswith("pbr_") for key in value)
    assert len(json.dumps(value)) < 2000
    assert value["server_rendering"]["rendering_location"] == "server"
    assert not value["server_rendering"]["hardware_accelerated"]
    validate_camera(value["server_camera"])
    assert "pbr_pose" in source  # Do not mutate the executing worker's observation.


def test_native_camera_derived_orbit_stays_inside_control_contract():
    pose = camera_pose(projection())
    validate_camera(pose)
    np.testing.assert_allclose(pose["target"], [0, -0.6, 0.8], atol=1e-7)


def test_server_html_keeps_controls_without_gpu_modules_or_scene_loaders():
    original = """<html lang="en" data-room="bedroom"><head>
      <script src="/assets/laundry-web.js" defer></script>
      <script src="/assets/laundry-rover-web.js" defer></script>
      <script type="importmap">{"imports":{"three":"large"}}</script>
      <script src="/pbr/bedroom-addon.js" defer></script>
      <script src="/pbr/native-switches-addon.js" defer></script>
      <script type="module" src="/assets/room-camera.js"></script>
      </head><body>Room controls</body></html>"""
    value = server_room_html(original)
    assert 'data-room="bedroom"' in value
    assert 'data-room-rendering="server"' in value
    assert "/assets/room-server.js" in value and "Room controls" in value
    assert "/assets/laundry-web.js" in value and "/assets/laundry-rover-web.js" in value
    assert "importmap" not in value and "/pbr/" not in value and "room-camera.js" not in value


@pytest.mark.parametrize("room", ("living-room", "bedroom", "laundry"))
@pytest.mark.parametrize("mode", ("manual", "robot"))
def test_room_launch_uses_matching_server_worker_without_changing_selection(room, mode, tmp_path):
    received = []
    live = SimpleNamespace(_launch=lambda *args, **kwargs: received.append((args, kwargs)))
    wrap_server_launcher(live, room, mode=mode, checkout=tmp_path)
    name = room.removesuffix("-room")
    runner = Path("open-" + name + "-pbr" + ("-manual" if mode == "manual" else "") + ".sh")
    selection = dict(action="frame")
    live._launch(runner, 3101, selection, extra_args=("--current",))
    args, kwargs = received[0]
    assert args == (tmp_path / "scripts/open-server-room.sh", 3101, selection)
    assert kwargs["extra_args"] == ("--current", "--room", room, "--mode", mode)


def test_renderer_mode_can_retain_original_browser_path(monkeypatch):
    monkeypatch.delenv("ROBOSCENARIO_ROOM_RENDERER", raising=False)
    assert server_rooms_enabled()
    monkeypatch.setenv("ROBOSCENARIO_ROOM_RENDERER", "browser")
    assert not server_rooms_enabled()
    monkeypatch.setenv("ROBOSCENARIO_ROOM_RENDERER", "unknown")
    with pytest.raises(ValueError):
        server_rooms_enabled()


def test_robot_camera_adaptor_validates_before_preserving_existing_control_path():
    received = []
    live = SimpleNamespace(
        update=lambda *args: received.append(("native", args)),
        _update=lambda *args: received.append(("camera", args)),
    )
    wrap_server_camera_controls(live)
    pose = camera_pose(projection())
    live.update("session", dict(camera_pose=pose))
    assert received[-1] == ("camera", ("session", dict(camera_pose=pose)))
    live.update("session", dict(action="frame"))
    assert received[-1][0] == "native"
    with pytest.raises(ValueError):
        live.update("session", dict(camera_pose=pose | dict(distance=50)))


@pytest.mark.parametrize("room,seed", [("living-room", 4101), ("bedroom", 5101), ("laundry", 3101)])
def test_server_robot_start_defers_scene_work_to_matching_worker(room, seed, tmp_path, monkeypatch):
    received = []
    view = ServerRobotSession(SimpleNamespace(root=tmp_path, checkout=tmp_path), room)
    view._launch = lambda *args, **kwargs: received.append((args, kwargs))
    monkeypatch.setattr("roboscenario.room_server_web.server_native_available", lambda *args: True)
    view.start(dict(seed=seed))
    assert received[0][1]["extra_args"] == ("--room", room, "--mode", "robot", "--current")
    for bad in [dict(seed=True), dict(seed=0), dict(seed=seed, layout="unqualified")]:
        with pytest.raises(ValueError):
            view.start(bad)
    assert len(received) == 1


def test_cpu_app_defers_unused_browser_bundle_checks_and_keeps_thin_pages(tmp_path, monkeypatch):
    import asyncio

    from roboscenario import bedroom_pbr_release, laundry_pbr_release, living_pbr_release
    from roboscenario.web import create_app

    def forbidden(*args, **kwargs):
        raise AssertionError("CPU startup loaded a browser bundle")

    for release in [living_pbr_release, bedroom_pbr_release, laundry_pbr_release]:
        monkeypatch.setattr(release, "verify", forbidden)
    monkeypatch.setenv("ROBOSCENARIO_ROOM_RENDERER", "server")
    app = create_app(tmp_path / "workspace", checkout=tmp_path)
    endpoints = {
        getattr(route, "path", None): getattr(route, "endpoint", None) for route in app.routes
    }
    assert endpoints["/api/app"]()["room_rendering"] == "server"
    for room in ["living-room", "bedroom", "laundry"]:
        document = server_room_html(endpoints["/" + room]())
        assert "room-server.js" in document and "importmap" not in document

    async def close():
        async with app.router.lifespan_context(app):
            pass

    asyncio.run(close())


def test_gpu_probe_requires_hardware_identity():
    from roboscenario.room_gpu_probe import check_device

    assert check_device("NVIDIA Corporation", "RTX A6000") == "RTX A6000"
    for vendor, device in [
        ("Mesa", "llvmpipe"),
        ("NVIDIA Corporation", "software"),
        ("NVIDIA Corporation", ""),
        ("Mesa", "Unknown"),
    ]:
        with pytest.raises(RuntimeError):
            check_device(vendor, device)
