"""Source storage is an explicit component profile with separate native checks."""

from xml.etree import ElementTree as ET

import pytest

from roboscenario.domestic_model import build
from roboscenario.household_scene import resolve_room as base_room
from roboscenario.storage_scene import (
    LAYOUT,
    NAME,
    available,
    process_room_xml,
    resolve_room,
    scene_summary,
    split_layout,
)


@pytest.mark.parametrize("room", ["living-room", "bedroom"])
def test_wrapper_preserves_existing_scene_locks(room):
    original = base_room(room, layout="rover")
    resolved = resolve_room(room, layout="rover")
    assert original.lock() == resolved.lock()
    assert original.xml == resolved.xml


def test_source_storage_is_one_articulated_component_with_original_source_maps():
    scene = resolve_room(layout=LAYOUT, source_pillows=True)
    assert scene.profile["storage"] == "painted_wooden_cabinet"
    assert scene.profile["layout"] == "rover"
    assert scene.xml == process_room_xml(build("living-room")[0], scene.profile)
    assembly = next(d for d in scene.definitions if d["id"].endswith("/assets/" + NAME))
    assert len(assembly["data"]["physics"]["joints"]) == 4
    assert assembly["data"]["visual"]["source"]["visual_triangles"] == 2227
    assert assembly["data"]["visual"]["source"]["geometry_decimated"] is False
    assert assembly["data"]["license"] == "CC0-1.0"
    assert any(
        name.endswith("normal.png")
        for name in assembly["data"]["visual"]["source"]["file_resources"]
    )
    body = ET.fromstring(scene.xml).find("./worldbody/body[@name='source-cabinet']")
    assert body.get("pos") == "-3 -1.5 0"
    models = scene_summary(scene)["assets"]
    assert models[NAME + "-drawer-left"]["visual_triangles"] == 325
    assert models[NAME + "-door-left"]["visual_triangles"] == 80
    assert len(scene.definitions) == 27  # 26 assets and their environment.
    original = base_room(layout="rover", source_pillows=True)
    previous = {d["id"].split("/assets/", 1)[1]: d for d in original.definitions[1:]}
    for definition in scene.definitions[1:]:
        body = definition["id"].split("/assets/", 1)[1]
        if body in previous:
            assert definition["name"] == previous[body]["name"]
            assert definition["data"]["kind"] == previous[body]["data"]["kind"]


def test_source_storage_rejects_other_rooms_and_unchecked_release(tmp_path, monkeypatch):
    from roboscenario import storage_scene

    with pytest.raises(ValueError, match="living room"):
        split_layout("bedroom", LAYOUT)
    monkeypatch.setattr(storage_scene, "ROOM_CHECK", tmp_path)
    assert available() is False
    (tmp_path / "qualification.json").write_text(
        '{"passed":true,"layout":"rover-source-storage","implementation_sha256":{}}'
    )
    assert available() is False


def test_source_profile_is_checked_before_launch(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from roboscenario import domestic_web, storage_scene

    live = domestic_web.LiveDomestic(SimpleNamespace(checkout=tmp_path), "living-room")
    calls = []
    monkeypatch.setattr(storage_scene, "available", lambda: False)
    monkeypatch.setattr(live, "_launch", lambda *a, **kw: calls.append((a, kw)))
    with pytest.raises(ValueError, match="unavailable"):
        live.start(dict(seed=4101, layout=LAYOUT))
    assert not calls


def test_source_room_http_inventory_matches_compiled_components(tmp_path):
    from pathlib import Path

    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    with TestClient(create_app(tmp_path / "workspace", checkout=Path(__file__).parents[1])) as http:
        before = http.get("/api/runs").json()
        query = "?assets=scanned&layout=" + LAYOUT
        description = http.get("/api/living-room" + query).json()
        resolved = http.get("/api/living-room/scene" + query).json()
        assert description["scene_identity"]["sha256"] == resolved["lock"]["scene_sha256"]
        assert description["scene_identity"]["profile"]["storage"] == "painted_wooden_cabinet"
        assert len(description["fixtures"]) == 14
        assert description["asset_models"][NAME + "-drawer-right"]["visual_triangles"] == 325
        assert description["current"] is True
        assert "layouts" not in description
        assert http.get("/api/bedroom?layout=" + LAYOUT).status_code == 400
        assert http.get("/api/runs").json() == before
