import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from roboscenario.material_web import LiveMaterials
from roboscenario.web import create_app


def test_material_commands_validate_before_native_call(monkeypatch):
    live = LiveMaterials(None)
    monkeypatch.setattr(live, "_update", lambda session, value: value)
    for value in (
        {"steps": 0},
        {"steps": True},
        {"steps": 11},
        {"target": math.inf},
        {"target": True},
        {"target": -1},
        {"action": "record"},
        {"camera": "wrist"},
    ):
        with pytest.raises(ValueError):
            live.update("test", value)
    assert live.update("test", {"steps": 4}) == {"steps": 4}
    assert live.update("test", {"target": 1.8}) == {"target": 1.8}
    assert live.update("test", {"action": "grip"}) == {"action": "grip"}
    assert live.update("test", {"action": "release"}) == {"action": "release"}
    assert live.update("test", {"action": "detail"}) == {"action": "detail"}
    assert live.update("test", {"camera": "material"}) == {"camera": "material"}


@pytest.mark.parametrize(
    "mode", ["cloth", "panda-cloth", "laundry-cloth", "soft-toy", "soft-toy-local", "sewn-garment"]
)
def test_material_live_view_creates_no_saved_job(tmp_path, monkeypatch, mode):
    def start(self, value):
        self.session = "material-test"
        return dict(
            session=self.session, mode=value["mode"], recording=False, image="native-pixels"
        )

    monkeypatch.setattr(LiveMaterials, "start", start)
    app = create_app(tmp_path / "workspace", checkout=Path(__file__).resolve().parents[1])
    with TestClient(app) as http:
        before = http.get("/api/runs").json()
        assert http.get("/materials").status_code == 200
        r = http.post("/api/materials/interaction", json={"mode": mode})
        assert r.status_code == 201 and r.json()["recording"] is False
        assert http.get("/api/runs").json() == before
        assert http.post("/api/materials/interaction/material-test/stop").status_code == 204
        assert not list((tmp_path / "workspace/jobs").iterdir())


@pytest.mark.parametrize(
    "mode,capability",
    [
        ("soft-toy", "soft_scan_profile_available"),
        ("soft-toy-local", "local_soft_scan_profile_available"),
    ],
)
def test_unqualified_local_soft_profile_does_not_launch(monkeypatch, mode, capability):
    from roboscenario import scanned_room_detail

    monkeypatch.setattr(scanned_room_detail, capability, lambda: False)
    with pytest.raises(ValueError, match="qualify"):
        LiveMaterials(None).start({"mode": mode})


def test_unqualified_garment_does_not_launch(monkeypatch):
    from roboscenario import garment_profile

    monkeypatch.setattr(garment_profile, "available", lambda: False)
    with pytest.raises(ValueError, match="qualify"):
        LiveMaterials(None).start({"mode": "sewn-garment"})


def test_expensive_native_material_steps_have_time_to_respond(monkeypatch):
    from roboscenario.kitchen_live import NativeRoomSession

    monkeypatch.setattr(NativeRoomSession, "_call", lambda self, command, *, timeout: timeout)
    live = LiveMaterials(None)
    assert live._call({"steps": 4}) >= 120
    assert live._call({"action": "detail"}) >= 120
    assert live._call({"mode": "sewn-garment"}) >= 360
