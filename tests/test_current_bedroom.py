"""Current CAD furniture keeps stable tasks and portable assembly semantics."""

from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario import cad_room, current_bedroom, storage_scene
from roboscenario.cad_assembly import attach_assembly, read_asset


def test_wardrobe_scale_changes_density_properties_but_not_hinge_angles():
    asset = read_asset(current_bedroom.WARDROBE)
    root = ET.fromstring("<mujoco><compiler angle='degree'/><worldbody/></mujoco>")
    attach_assembly(root, current_bedroom.WARDROBE, name="closet", scale=0.5)
    for link in asset["links"]:
        name = "closet" + link["name"][len("wardrobe") :]
        body = root.find(".//body[@name='" + name + "']")
        assert float(body.find("inertial").get("mass")) == pytest.approx(link["mass_kg"] / 8)
        if link["joint"]:
            assert np.allclose(np.fromstring(body.find("joint").get("range"), sep=" "), [0, 105])
            assert body.find("site").get("name") == name + "_handle_site"


def test_current_wardrobe_replaces_old_body_and_keeps_stored_items():
    old = cad_room.resolve_room("bedroom", layout=cad_room.LAYOUT)
    scene = current_bedroom.resolve_room("bedroom", layout=cad_room.LAYOUT)
    root = ET.fromstring(scene.xml)
    assert root.find(".//geom[@name='wardrobe_side_-1']") is None
    for name in ("wardrobe-left", "wardrobe-right"):
        assert len(root.findall(".//body[@name='" + name + "']")) == 1
        fixture = next(f for f in scene.provenance["cad_fixtures"] if f["id"] == name)
        assert fixture["view"] == "wardrobe"
        assert fixture["manual_drive"]["force"] == 12
    before = ET.fromstring(old.xml)
    for name in ("dresser", "wardrobe-linen", "wardrobe-jumper", "bedroom-phone"):
        assert ET.tostring(root.find(".//body[@name='" + name + "']")) == ET.tostring(
            before.find(".//body[@name='" + name + "']")
        )
    summary = current_bedroom.scene_summary(scene)
    for name in ("wardrobe", "wardrobe-left", "wardrobe-right", "dresser"):
        assert summary["assets"][name]["representation"].startswith("CAD assembly")
    assert scene.profile["cad_assets"] == [old.profile["cad_asset"], "cad-wardrobe"]
    component = next(d for d in scene.definitions if d["id"].endswith("/assets/wardrobe"))
    assert len(component["data"]["physics"]["joints"]) == 2


def test_current_bedroom_preserves_living_room_identity():
    previous = storage_scene.resolve_room(
        layout=storage_scene.LAYOUT, toys="scanned", source_pillows=True
    )
    current = current_bedroom.resolve_room(
        layout=storage_scene.LAYOUT, toys="scanned", source_pillows=True
    )
    assert previous.lock() == current.lock()


def test_unqualified_current_wardrobe_is_not_exposed(tmp_path, monkeypatch):
    monkeypatch.setattr(current_bedroom, "CHECK", tmp_path)
    assert current_bedroom.available() is False
    with pytest.raises(ValueError, match="unavailable"):
        current_bedroom.validate_live_layout("bedroom", cad_room.LAYOUT)


@pytest.mark.parametrize("fraction,reached", [(0.35, False), (0.97, True)])
def test_frontend_reports_measured_fixture_completion(fraction, reached, monkeypatch):
    from types import SimpleNamespace

    from roboscenario.domestic_web import LiveDomestic

    live = LiveDomestic(SimpleNamespace(checkout=None), "bedroom")
    monkeypatch.setattr(
        live,
        "_update",
        lambda *_: dict(fixture_states={"wardrobe-left": fraction}, message="Wardrobe opened."),
    )
    reply = live.update("test", {"fixture": "wardrobe-left", "open": True})
    assert reply["fixture_motion"]["target_reached"] is reached
    assert reply["fixture_motion"]["open_fraction"] == fraction
    if not reached:
        assert reply["message"].startswith("Stopped at 35%")
