"""Live viewer HTTP controls and camera routing; no simulator runs or datasets."""

import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from roboscenario.household_live_web import LiveHouseholdRobot
from roboscenario.web import create_app


def test_current_scanned_assets_fail_closed_and_only_current_layout_launches(monkeypatch):
    from types import SimpleNamespace

    from roboscenario import (
        household_live_web,
        scanned_room_detail,
        source_pillow_detail,
        storage_scene,
    )

    view = LiveHouseholdRobot(SimpleNamespace(checkout=Path("/tmp")))
    calls = []
    monkeypatch.setattr(
        source_pillow_detail, "source_pillow_rover_profile_available", lambda: False
    )
    monkeypatch.setattr(household_live_web, "native_room_runner", lambda *args: Path("viewer.sh"))
    monkeypatch.setattr(view, "_launch", lambda *args, **kwargs: calls.append((args, kwargs)))
    # Current-room resolution is independently qualified; this unit checks the
    # session adapter after selection, including a missing native asset profile.
    monkeypatch.setattr(
        household_live_web, "current_room", lambda *args: (storage_scene.LAYOUT, "scanned")
    )
    monkeypatch.setattr(scanned_room_detail, "scanned_toy_profile_available", lambda: False)
    with pytest.raises(ValueError, match="unavailable"):
        view.start({"seed": 4101, "assets": "scanned"})
    for assets in ("unknown", True, ["scanned"], {"scanned": True}):
        with pytest.raises(ValueError):
            view.start({"seed": 4101, "assets": assets})
    assert not calls
    with pytest.raises(ValueError, match="unavailable"):
        view.start({"seed": 4101})
    monkeypatch.setattr(scanned_room_detail, "scanned_toy_profile_available", lambda: True)
    view.start({"seed": 4101})
    assert calls[-1][1] == {"extra_args": ("--assets", "scanned", "--layout", storage_scene.LAYOUT)}
    view.start({"seed": 4101, "assets": "scanned"})
    assert calls[-1][1] == {"extra_args": ("--assets", "scanned", "--layout", storage_scene.LAYOUT)}
    monkeypatch.setattr(source_pillow_detail, "source_pillow_rover_profile_available", lambda: True)
    view.start({"seed": 4101, "assets": "scanned"})
    assert calls[-1][1] == {
        "extra_args": ("--assets", "scanned", "--layout", storage_scene.LAYOUT, "--source-pillows")
    }


def test_live_robot_commands_reject_nonfinite_or_wrong_size_before_native_call(monkeypatch):
    view = LiveHouseholdRobot(None)
    calls = []
    monkeypatch.setattr(view, "_update", lambda session, value: calls.append(value) or value)
    valid = dict(drive=[0, 0, 0], arm=[0, 0, 0, 0, 0, 0], gripper=-1)
    assert view.update("test", valid) == valid
    for value in (
        dict(valid, drive=[math.inf, 0, 0]),
        dict(valid, arm=[0] * 5),
        dict(valid, gripper=True),
        dict(valid, drive=[True, 0, 0]),
        dict(action="record"),
        dict(camera="wrist-orbit"),
        dict(primary_camera="wrist"),
        dict(grasp="sofa"),
        dict(grasp=["toy-car"]),
    ):
        with pytest.raises(ValueError):
            view.update("test", value)
    assert calls == [valid]
    assert view.update("test", {"primary_camera": "front"}) == {"primary_camera": "front"}
    assert view.update("test", {"primary_camera": "scene"}) == {"primary_camera": "scene"}
    assert view.update("test", {"grasp": "toy-car"}) == {"grasp": "toy-car"}
    assert view.update("test", {"action": "cancel-grasp"}) == {"action": "cancel-grasp"}


def test_robot_view_http_has_distinct_camera_sources_and_no_run_job(tmp_path, monkeypatch):
    from roboscenario.living_pbr_web import LivePBRLiving

    def start(self, value):
        if value != {"seed": 4101}:
            raise ValueError("Choose a listed seed")
        self.session = "live-test"
        return dict(
            session=self.session,
            recording=False,
            primary_camera="front",
            cameras={
                "front": dict(native_camera="rover_front", image="front-pixels"),
                "wrist": dict(native_camera="robot0_eye_in_hand", image="wrist-pixels"),
            },
        )

    def update(self, session, value):
        if session != self.session:
            raise KeyError(session)
        return dict(session=session, recording=False, command=value)

    monkeypatch.setattr(LiveHouseholdRobot, "start", start)
    monkeypatch.setattr(LivePBRLiving, "start", start)
    monkeypatch.setattr(LiveHouseholdRobot, "_update", update)
    app = create_app(tmp_path / "workspace", checkout=Path(__file__).resolve().parents[1])
    with TestClient(app) as http:
        before = http.get("/api/runs").json()
        response = http.post("/api/living-room/robot-view", json={"seed": 4101})
        assert response.status_code == 201
        data = response.json()
        assert data["session"] == "live-test"
        assert data["recording"] is False
        assert data["primary_camera"] == "front"
        assert data["cameras"]["front"]["native_camera"] == "rover_front"
        assert data["cameras"]["wrist"]["native_camera"] == "robot0_eye_in_hand"
        assert data["cameras"]["front"]["image"] != data["cameras"]["wrist"]["image"]
        assert http.get("/api/runs").json() == before
        assert http.post("/api/living-room/interaction", json={"seed": 4101}).status_code == 409
        assert http.post("/api/living-room/cleanup-trials", json={"seed": 4101}).status_code == 409
        assert (
            http.post(
                "/api/living-room/robot-view/live-test",
                json={"drive": [0, 0, 0], "arm": [0] * 6, "gripper": -1},
            ).status_code
            == 200
        )
        assert http.post("/api/living-room/robot-view/live-test/stop").status_code == 204
        assert not list((tmp_path / "workspace/jobs").iterdir())
