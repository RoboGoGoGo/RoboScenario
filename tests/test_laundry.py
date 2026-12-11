import pytest

from roboscenario.laundry import LaundryRoom, audit_seed
from roboscenario.laundry_model import SEEDS, VIEWS


@pytest.mark.parametrize("seed", SEEDS)
def test_native_laundry_open_withdraw_place_close(seed):
    pytest.importorskip("mujoco")
    receipt = audit_seed(seed)
    assert receipt["passed"], receipt
    assert receipt["opened"]["support"] == ["drum_load_surface"]
    assert receipt["transfer"]["support"] == ["basket_floor"]
    assert receipt["closed_door_blocks_transfer"]
    assert receipt["closed"]["placed"]


def test_native_laundry_reset_restores_the_seeded_item():
    pytest.importorskip("mujoco")
    room = LaundryRoom(SEEDS[0])
    try:
        before = room.state()
        room.go_door(True)
        assert room.transfer()
        assert room.state()["placed"]
        room.reset(SEEDS[0])
        assert room.state() == before
        with pytest.raises(ValueError, match="listed"):
            room.command({"view": ["overview"]})
    finally:
        room.close()


@pytest.mark.parametrize("fixture", ["dryer", "storage"])
def test_fixture_doors_clear_the_furnished_room(fixture):
    pytest.importorskip("mujoco")
    room = LaundryRoom(SEEDS[0])
    try:
        room.move_fixture(fixture, True)
        assert room.state()["fixtures"][fixture] > 95
        assert room.state()["stored"]
        room.move_fixture(fixture, False)
        assert abs(room.state()["fixtures"][fixture]) < 3
    finally:
        room.close()


def test_bottle_placement_keeps_the_softener_supported_on_its_shelf():
    pytest.importorskip("mujoco")
    room = LaundryRoom(SEEDS[0])
    try:
        room.hands.select("softener")
        room.hands.pick()
        room.state()  # Live requests independently inspect the held state.
        room.hands.release(place=True)
        body = room.hands.bodies["softener"]
        assert room.hands.held is None
        assert room.hands._supported(body)
        assert room.data.xipos[body, 2] > 1.97
    finally:
        room.close()


def test_laundry_page_and_live_protocol(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    launcher = tmp_path / "laundry.sh"
    launcher.write_text(
        """while IFS= read -r row; do
  printf '{"reply":%s}\n' "$row"
done
"""
    )
    monkeypatch.setattr("roboscenario.laundry_web.laundry_runner", lambda *_: launcher)
    app = create_app(tmp_path / "workspace")
    with TestClient(app) as http:
        assert 'href="/laundry"' in http.get("/").text
        assert "Linen &amp; Clay" in http.get("/laundry").text
        assert http.get("/assets/laundry-web.js").status_code == 200
        scene = http.get("/api/laundry").json()
        assert scene["runtime_ready"] and scene["seeds"] == list(SEEDS)
        assert {row["id"] for row in scene["views"]} == VIEWS.keys()
        assert http.get("/api/laundry/previews/bad-camera").status_code == 404
        base = "/api/laundry/interaction"
        assert http.post(base, json={"seed": True}).status_code == 400
        assert http.post(base, json={"seed": SEEDS[0], "view": []}).status_code == 400
        response = http.post(base, json={"seed": SEEDS[0], "view": "transfer"})
        assert response.status_code == 201
        start = response.json()
        assert start["reply"] == {"view": "transfer"}
        session = f"{base}/{start['session']}"
        assert http.post(base, json={"seed": SEEDS[1]}).status_code == 409
        assert http.post(session, json={"action": "unknown"}).status_code == 400
        assert http.post(session, json={"action": "open"}).json()["reply"] == {"action": "open"}
        assert http.post(session, json={"action": "detail"}).json()["reply"] == {"action": "detail"}
        assert http.post(session, json={"action": "frame"}).json()["reply"] == {"action": "frame"}
        assert http.post(session, json={"focus": "washer-drum"}).json()["reply"] == {
            "focus": "washer-drum"
        }
        assert http.post(session, json={"fixture": "washer-drum", "open": True}).json()[
            "reply"
        ] == {"fixture": "washer-drum", "open": True}
        assert http.post(session, json={"fixture": "washer-drum", "open": 1}).status_code == 400
        assert http.post(f"{session}/stop").status_code == 204
        assert http.post(session, json={"action": "close"}).status_code == 404
        assert (tmp_path / "workspace/laundry-interaction.log").is_file()
