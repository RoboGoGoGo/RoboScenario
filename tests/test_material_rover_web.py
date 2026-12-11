"""Native session validation and recording-free HTTP mode boundaries."""

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from roboscenario.material_rover_web import LiveMaterialRover, install_material_rover_routes


def test_bad_robot_commands_never_reach_the_native_worker(monkeypatch):
    rover = LiveMaterialRover(None)
    calls = []
    monkeypatch.setattr(rover, "_update", lambda session, value: calls.append(value) or value)
    valid = dict(drive=[0, 0, 0], arm=[0] * 6, gripper=-1)
    assert rover.update("session", valid) == valid
    for value in (
        dict(valid, drive=[float("nan"), 0, 0]),
        dict(valid, arm=[0] * 7),
        dict(valid, gripper=True),
        dict(valid, drive=[True, 0, 0]),
        dict(action="record"),
        dict(grasp="wardrobe-linen"),
        dict(primary_camera="wrist"),
        dict(view=[]),
        dict(camera="wrist-orbit"),
    ):
        with pytest.raises(ValueError):
            rover.update("session", value)
    assert calls == [valid]


def test_current_worker_requires_the_exact_release_and_current_launcher(monkeypatch):
    from roboscenario import bedroom_current_materials, material_rover_release, material_rover_web

    scene = SimpleNamespace(lock=lambda: dict(scene_sha256="current-room"))
    monkeypatch.setattr(bedroom_current_materials, "resolve_room", lambda: scene)
    checked = []
    monkeypatch.setattr(material_rover_release, "verify", lambda identity: checked.append(identity))
    monkeypatch.setattr(material_rover_web, "native_room_runner", lambda checkout, name: Path(name))
    rover = LiveMaterialRover(SimpleNamespace(checkout=Path("/tmp")))
    calls = []
    monkeypatch.setattr(rover, "_launch", lambda *args, **kwargs: calls.append((args, kwargs)))
    rover.start(dict(seed=5101, layout="rover-cad-dresser"))
    assert checked == ["current-room"]
    assert calls == [
        (
            (Path("open-bedroom-robot.sh"), 5101, dict(action="frame")),
            dict(extra_args=("--current",)),
        )
    ]
    for value in (
        dict(seed=True),
        dict(seed=1),
        dict(seed=5101, assets="scanned"),
        dict(seed=5101, layout="original"),
    ):
        with pytest.raises(ValueError):
            rover.start(value)
    assert len(calls) == 1


def test_http_preserves_mode_exclusion_and_creates_no_job(tmp_path, monkeypatch):
    jobs = SimpleNamespace(root=tmp_path, list=lambda: [])
    manual = SimpleNamespace(mode_lock=threading.RLock(), session="manual-session")
    rover = LiveMaterialRover(jobs)
    calls = []
    monkeypatch.setattr(
        rover, "start", lambda value: calls.append(value) or dict(session="robot", recording=False)
    )
    app = FastAPI()
    install_material_rover_routes(app, jobs, manual, rover)
    with TestClient(app) as http:
        assert http.post("/api/bedroom/robot-view", json=dict(seed=5101)).status_code == 409
        manual.session = None
        jobs.list = lambda: [dict(status="running")]
        assert http.post("/api/bedroom/robot-view", json=dict(seed=5101)).status_code == 409
        assert not calls
        jobs.list = lambda: []
        response = http.post("/api/bedroom/robot-view", json=dict(seed=5101))
        assert response.status_code == 201 and response.json()["recording"] is False
        assert list(tmp_path.iterdir()) == []
        assert (
            http.post("/api/bedroom/robot-view/robot", json=dict(action="record")).status_code
            == 400
        )
