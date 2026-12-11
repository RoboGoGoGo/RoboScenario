import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from roboscenario import laundry_latched_scene, laundry_rover_release, laundry_rover_web
from roboscenario.laundry_rover_web import LiveLaundryRover, install_laundry_rover_routes


def test_bad_robot_inputs_never_reach_the_native_worker(monkeypatch):
    rover = LiveLaundryRover(None)
    calls = []
    monkeypatch.setattr(rover, "_update", lambda session, value: calls.append(value) or value)
    valid = dict(drive=[0, 0, 0], arm=[0]*6, gripper=-1)
    assert rover.update("session", valid) == valid
    assert rover.update("session", dict(view="cupboard")) == dict(view="cupboard")
    for value in (
        dict(valid, drive=[float("nan"), 0, 0]), dict(valid, gripper=True),
        dict(valid, arm=[0]*7), dict(valid, drive=[True, 0, 0]),
        dict(action="record"), dict(grasp="towel_cream"), dict(view="bed"),
        dict(view=[]), dict(primary_camera="wrist"),
    ):
        with pytest.raises(ValueError):
            rover.update("session", value)
    assert len(calls) == 2


def test_current_and_private_launchers_remain_distinct(monkeypatch):
    scene = SimpleNamespace(lock=lambda: dict(scene_sha256="room"))
    monkeypatch.setattr(laundry_latched_scene, "resolve_latched_room", lambda: scene)
    checked, calls = [], []
    monkeypatch.setattr(laundry_rover_release, "verify", lambda identity: checked.append(identity))
    monkeypatch.setattr(laundry_rover_web, "native_room_runner", lambda checkout, name: Path(name))
    rover = LiveLaundryRover(SimpleNamespace(checkout=Path("/tmp")))
    monkeypatch.setattr(rover, "_launch", lambda *args, **kwargs: calls.append((args, kwargs)))
    rover.start(dict(seed=3101, layout="rover"))
    assert checked == ["room"]
    assert calls[0] == ((Path("open-laundry-robot.sh"), 3101, dict(action="frame")), dict(extra_args=()))
    rover.qualified = False
    rover.start(dict(seed=3101))
    assert calls[-1][1] == dict(extra_args=("--candidate",))
    for value in (dict(seed=True), dict(seed=1), dict(seed=3101, layout="original"), dict(seed=3101, assets="scanned")):
        with pytest.raises(ValueError):
            rover.start(value)
    assert len(calls) == 2


def test_http_excludes_manual_and_active_jobs_without_creating_jobs(tmp_path, monkeypatch):
    jobs = SimpleNamespace(root=tmp_path, list=lambda: [])
    manual = SimpleNamespace(mode_lock=threading.RLock(), session="manual")
    rover = LiveLaundryRover(jobs)
    calls = []
    monkeypatch.setattr(rover, "start", lambda value: calls.append(value) or dict(session="robot", recording=False))
    app = FastAPI()
    install_laundry_rover_routes(app, jobs, manual, rover)
    with TestClient(app) as client:
        assert client.post("/api/laundry/robot-view", json=dict(seed=3101)).status_code == 409
        manual.session = None
        jobs.list = lambda: [dict(status="running")]
        assert client.post("/api/laundry/robot-view", json=dict(seed=3101)).status_code == 409
        assert not calls
        jobs.list = lambda: []
        response = client.post("/api/laundry/robot-view", json=dict(seed=3101))
        assert response.status_code == 201 and response.json()["recording"] is False
        assert client.post("/api/laundry/robot-view/robot", json=dict(action="record")).status_code == 400
    assert list(tmp_path.iterdir()) == []
