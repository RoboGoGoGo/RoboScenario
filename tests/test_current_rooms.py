"""One current room across plain links, legacy bookmarks and live runners."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from roboscenario import cad_room, current_rooms, furniture_room, storage_scene


@pytest.mark.parametrize(
    "room,old_layout,assets",
    [
        ("living-room", None, None),
        ("living-room", "original", "authored"),
        ("living-room", "rover", "scanned"),
        ("bedroom", None, None),
        ("bedroom", "original", "authored"),
        ("bedroom", "rover", None),
    ],
)
def test_old_selections_migrate_to_current(room, old_layout, assets):
    expected = (
        (storage_scene.LAYOUT, "scanned")
        if room == "living-room"
        else (cad_room.LAYOUT, "authored")
    )
    assert current_rooms.current_room(room, old_layout, assets) == expected


def test_unavailable_current_asset_does_not_fall_back(monkeypatch):
    monkeypatch.setattr(furniture_room, "available", lambda: False)
    with pytest.raises(ValueError, match="unavailable"):
        current_rooms.current_room("bedroom")


@pytest.mark.parametrize("layout", [None, "original", "rover"])
def test_laundry_has_one_current_arrangement(layout):
    assert current_rooms.current_laundry(layout) == "rover"


def test_live_runner_defaults_match_current_inventory(monkeypatch):
    from roboscenario import domestic_web, household_live_web, laundry_web

    root = Path(__file__).parents[1]
    jobs = SimpleNamespace(checkout=root)
    instances = [
        (domestic_web.LiveDomestic(jobs, "bedroom"), 5101, "rover-cad-dresser"),
        (household_live_web.LiveHouseholdRobot(jobs), 4101, "rover-source-storage"),
        (laundry_web.LiveLaundry(jobs), 3101, "rover"),
    ]
    for live, seed, expected in instances:
        calls = []
        monkeypatch.setattr(live, "_launch", lambda *a, **kw: calls.append((a, kw)))
        live.start({"seed": seed})
        extra = calls[0][1]["extra_args"]
        assert extra[extra.index("--layout") + 1] == expected
        if expected == storage_scene.LAYOUT:
            assert extra[extra.index("--assets") + 1] == "scanned"


def test_plain_http_room_links_resolve_latest_without_version_choices(tmp_path):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    with TestClient(
        create_app(tmp_path / "workspace", checkout=Path(__file__).parents[1])
    ) as client:
        before = client.get("/api/runs").json()
        for room, expected in [
            ("living-room", storage_scene.LAYOUT),
            ("bedroom", cad_room.LAYOUT),
            ("laundry", "rover"),
        ]:
            plain = client.get("/api/" + room).json()
            old = client.get("/api/" + room + "?layout=original").json()
            assert plain["layout"] == old["layout"] == expected
            assert plain["current"] and "layouts" not in plain
            if room != "laundry":
                assert plain["scene_identity"] == old["scene_identity"]
                assert (
                    client.get("/api/" + room + "/scene").json()["lock"]["scene_sha256"]
                    == plain["scene_identity"]["sha256"]
                )
        assert client.get("/api/runs").json() == before
