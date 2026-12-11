"""Current furniture release, dynamic fixture inventory and native provenance."""

from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from roboscenario import furniture_room


def test_checked_release_has_twelve_joints_and_preserves_sleeping_surfaces():
    assert furniture_room.available()
    scene = furniture_room.resolve_room("bedroom", layout=furniture_room.LAYOUT)
    root = ET.fromstring(scene.xml)
    fixtures = scene.provenance["cad_fixtures"]
    assert sum(bool(f["joint"]) for f in fixtures) == 12
    for name in ["bed_mattress", "bed_mattress_contact", "bed_duvet"]:
        assert root.find(".//body[@name='bed']/geom[@name='" + name + "']") is not None
    for name in ["desk-drawer", "bed-drawer-left", "bed-drawer-right"]:
        assert root.find(".//body[@name='" + name + "']/joint") is not None
    summary = furniture_room.scene_summary(scene)
    for name in ["desk", "bed", "nightstand-left", "nightstand-right", "wardrobe", "dresser"]:
        assert summary["assets"][name]["representation"].startswith("CAD assembly")


def test_current_release_gates_native_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(furniture_room, "RELEASE", tmp_path / "not-published.json")
    assert furniture_room.available() is False
    with pytest.raises(ValueError, match="unavailable"):
        furniture_room.validate_live_layout("bedroom", furniture_room.LAYOUT)


def test_new_storage_controls_are_accepted_after_current_room_launch(monkeypatch):
    from roboscenario.domestic_web import LiveDomestic

    root = Path(__file__).parents[1]
    live = LiveDomestic(SimpleNamespace(checkout=root), "bedroom")
    monkeypatch.setattr(live, "_launch", lambda *_args, **_kw: {})
    live.start({"seed": 5101})
    monkeypatch.setattr(
        live, "_update", lambda _, value: dict(fixture_states={value["fixture"]: 0.97})
    )
    for name in ["desk-drawer", "bed-drawer-left", "bed-drawer-right"]:
        assert live.update("test", {"fixture": name, "open": True})["fixture_motion"][
            "target_reached"
        ]
    with pytest.raises(ValueError):
        live.update("test", {"fixture": "nonexistent-drawer", "open": True})


def test_current_http_inventory_and_lock_include_all_new_storage(tmp_path):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    with TestClient(
        create_app(tmp_path / "workspace", checkout=Path(__file__).parents[1])
    ) as client:
        before = client.get("/api/runs").json()
        scene = client.get("/api/bedroom").json()
        assert scene["current"] and "layouts" not in scene
        assert len(scene["fixtures"]) == 18
        assert sum(bool(f.get("joint")) for f in scene["fixtures"]) == 12
        assert (
            client.get("/api/bedroom/scene").json()["lock"]["scene_sha256"]
            == scene["scene_identity"]["sha256"]
        )
        assert scene["robot_trials"] == []
        assert client.get("/api/runs").json() == before
