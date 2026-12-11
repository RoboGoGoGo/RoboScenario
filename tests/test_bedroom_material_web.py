"""Current-room metadata promotion and incremental native command routing."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from roboscenario import bedroom_current_materials, current_rooms


def test_public_identity_retains_exact_candidate_model_and_component_closures():
    from robogogogo_sdk.scenarios import component_reference

    from roboscenario.bedroom_textiles import resolve_candidate

    candidate = resolve_candidate()
    current = bedroom_current_materials.promotion_scene()
    assert current.xml == candidate.xml and current.portable_xml == candidate.portable_xml
    assert candidate.resources.items() <= current.resources.items()
    assert current.definitions[0]["id"] == "roboscenario/rooms/bedroom/current"
    assert (
        current.provenance["qualified_candidate_scene_sha256"] == candidate.lock()["scene_sha256"]
    )
    assert current.definitions[0]["data"]["native"]["assets"] == [
        component_reference(d) for d in current.definitions[1:]
    ]
    phone = next(d for d in current.definitions if d["id"].endswith("/assets/bedroom-phone"))
    assert len(phone["data"]["physics"]["native_equalities_xml"]) == 2
    linen = next(d for d in current.definitions if d["id"].endswith("/assets/wardrobe-linen"))
    assert any("laundry_terry" in v for v in linen["data"]["visual"]["native_assets"].values())
    surface = linen["data"]["visual"]["source"]
    assert surface["license"] == "CC0-1.0" and surface["maps_resampled"] is False
    assert set(surface["maps"]) == {"color", "normal", "roughness"}
    assert all(name in linen["resources"] for name in surface["maps"].values())


def test_installed_but_invalid_material_release_never_downgrades(monkeypatch):
    monkeypatch.setattr(bedroom_current_materials, "installed", lambda: True)
    monkeypatch.setattr(bedroom_current_materials, "available", lambda: False)
    with pytest.raises(ValueError, match="material qualification is unavailable"):
        current_rooms.current_room("bedroom")


def test_frame_and_in_progress_fixture_reply_survive_live_protocol(monkeypatch):
    from roboscenario.domestic_web import LiveDomestic

    live = LiveDomestic(SimpleNamespace(checkout=Path(__file__).parents[1]), "bedroom")
    monkeypatch.setattr(live, "_launch", lambda *a, **k: {})
    live.start({"seed": 5101})
    monkeypatch.setattr(
        live,
        "_update",
        lambda _, value: dict(
            simulation_running=True, message="Opening…", fixture_states={"desk-drawer": 0.2}
        ),
    )
    assert live.update("test", {"action": "frame"})["simulation_running"]
    reply = live.update("test", {"fixture": "desk-drawer", "open": True})
    assert not reply["fixture_motion"]["target_reached"]
    assert reply["message"] == "Opening…"
    with pytest.raises(ValueError):
        live.update("test", {"fixture": "desk-drawer", "open": 1})
