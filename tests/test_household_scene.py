"""Migration preserves native scenes while distinguishing explicit asset variants."""

from xml.etree import ElementTree as ET

import pytest

from roboscenario.domestic_model import build
from roboscenario.household_scene import resolve_room, room_profile
from roboscenario.room_detail import detailed_room_xml


@pytest.mark.parametrize("room", ["living-room", "bedroom"])
def test_authored_profile_matches_existing_detailed_native_geometry(room):
    original = build(room)[0]
    scene = resolve_room(room)
    assert scene.xml == detailed_room_xml(original, room)
    assert build(room)[0] == original
    assert scene.definitions[0]["kind"] == "environment"
    assert all(v["kind"] == "asset" for v in scene.definitions[1:])
    names = {v["id"].split("/assets/")[1] for v in scene.definitions[1:]}
    assert "toy-chest" in names if room == "living-room" else "desk-chair" in names
    assert not scene.provenance["recording"]
    # Full original source PBR maps travel even when fast MuJoCo uses color only.
    assert any(
        n.endswith("normal.png")
        for source in scene.provenance["sources"]
        for n in source["file_resources"]
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(room="bedroom", toys="scanned"),
        dict(room="bedroom", source_pillows=True),
        dict(toys="unknown"),
        dict(source_pillows=1),
    ],
)
def test_unsupported_profile_is_rejected_before_native_runtime(kwargs):
    with pytest.raises(ValueError):
        room_profile(**kwargs)


def test_scene_lock_rejects_different_room_geometry():
    room = resolve_room()
    with pytest.raises(ValueError, match="identity changed"):
        resolve_room("bedroom", expected_lock=room.lock())
    assert ET.fromstring(room.xml).find(".//body[@name='toy-chest']") is not None


def test_scene_http_inventory_uses_registry_components_without_recording(tmp_path):
    from pathlib import Path

    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    with TestClient(create_app(tmp_path / "workspace", checkout=Path(__file__).parents[1])) as http:
        before = http.get("/api/runs").json()
        room = http.get("/api/living-room").json()
        response = http.get("/api/living-room/scene")
        assert response.status_code == 200
        scene = response.json()
        assert scene["lock"]["scene_sha256"] == room["scene_identity"]["sha256"]
        assert scene["recording"] is False
        components = scene["catalog"]["components"]
        assert sum(c["component"]["kind"] == "environment" for c in components) == 1
        assets = [c for c in components if c["component"]["kind"] == "asset"]
        assert len(assets) == 26
        assert any(c["component"]["id"].endswith("/assets/source-cabinet") for c in assets)
        assert room["asset_models"]["sofa"]["source"] == "Poly Haven"
        assert http.get("/api/bedroom?assets=scanned").status_code == 400
        assert http.get("/api/living-room/scene?assets=unknown").status_code == 400
        assert http.get("/api/runs").json() == before


def test_scanned_manual_profile_is_explicit_and_gated_before_launch(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from roboscenario import domestic_web

    calls = []
    live = domestic_web.LiveDomestic(SimpleNamespace(checkout=tmp_path), "living-room")
    monkeypatch.setattr(domestic_web, "native_room_runner", lambda *_: tmp_path / "runner")
    monkeypatch.setattr(live, "_launch", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(domestic_web, "scanned_toy_profile_available", lambda: False)
    with pytest.raises(ValueError, match="unavailable"):
        live.start(dict(seed=4101, assets="scanned"))
    assert not calls
    monkeypatch.setattr(domestic_web, "scanned_toy_profile_available", lambda: True)
    live.start(dict(seed=4101, assets="scanned"))
    assert calls[-1][1] == dict(
        extra_args=("--layout", "rover-source-storage", "--current", "--assets", "scanned")
    )
