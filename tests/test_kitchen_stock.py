import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from roboscenario import kitchen_stock
from roboscenario.kitchen_stock import landing_shelf_group, observer_pins, parse_scene
from roboscenario.kitchen_storage import parse_storage


@pytest.fixture
def scene():
    path = Path(__file__).resolve().parents[1] / "examples" / "kitchen-cedar-and-sage.json"
    return json.loads(path.read_text())


def test_flagship_scene_has_diverse_stock(scene):
    room, items, seeds = parse_scene(scene)
    assert room.envelope.windows and room.cold_storage
    assert len(items) >= 28 and len({item.asset.split("/")[1] for item in items}) >= 20
    assert len({item.station for item in items}) >= 5
    assert len(seeds) == 3


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("asset", "objaverse/../sample", "registry/category/instance"),
        ("station", "fake_worktop", "declared worktop"),
        ("offset_m", [1.4, 1.4], "outside the usable worktop"),
        ("yaw_deg", float("nan"), "finite numbers"),
    ],
)
def test_reject_invalid_object_locations(scene, field, value, match):
    scene["objects"][0][field] = value
    with pytest.raises(ValueError, match=match):
        parse_scene(scene)


def test_reject_conflicting_placements(scene):
    scene["objects"][1]["offset_m"] = scene["objects"][0]["offset_m"]
    with pytest.raises(ValueError, match="share a placement center"):
        parse_scene(scene)


def test_optional_wall_landing_has_a_native_top_at_the_declared_height(scene):
    shelf = {
        "center_from_back_m": 1.37,
        "projection_m": 0.18,
        "length_m": 0.32,
        "height_m": 1.02,
    }
    scene["landing_shelf"] = shelf
    room, items, seeds = parse_scene(scene)
    group = landing_shelf_group(shelf, room)
    (plank,) = group["fixtures"]
    assert group["group_pos"] == [0.02, -1.37]
    assert plank["type"] == "box"
    assert plank["pos"][2] + plank["size"][2] / 2 == pytest.approx(shelf["height_m"])
    assert len(items) == 50 and seeds == (1181, 1187, 1193)
    shelf["length_m"] = 1.9
    with pytest.raises(ValueError, match="Coordinates must be finite"):
        parse_scene(scene)


def test_shelf_address_and_observer_pose_validation(scene):
    chilled, dishes = "fridge_upper_shelf", "cupboard_upper_shelf"
    scene["objects"][0].update(station=chilled, offset_m=[0.0, 0.0])
    scene["views"]["entry-view"]["open_storage"] = {"bay": dishes, "fraction": 0.8}
    room, items, _ = parse_scene(scene)
    bays = parse_storage(scene["storage"], room)
    assert items[0].station == chilled
    assert bays[chilled].fixture == "fridge_cold_tower"
    assert (bays[dishes].fixture, bays[dishes].level) == ("upper_cabinet_2_beverage", 1)
    scene["views"]["entry-view"]["open_storage"]["bay"] = "not-a-bay"
    with pytest.raises(ValueError, match="declared storage bay"):
        parse_scene(scene)


def test_shelf_addresses_cannot_be_aliased(scene):
    scene["storage"] = {
        name: {"kind": "wall_cabinet", "group": "beverage", "index": 1} for name in ("one", "two")
    }
    with pytest.raises(ValueError, match="own native shelf address"):
        parse_scene(scene)


@pytest.mark.parametrize(
    "view,broken_camera,failed_seed,render_status,expected_exit",
    [
        ("audit", False, None, "not_requested", 0),
        ("render", False, None, "complete", 0),
        ("render", True, None, "failed", 2),
        ("render", True, 1187, "failed", 1),
    ],
)
def test_scene_receipt_survives_render_failure(
    scene, tmp_path, monkeypatch, view, broken_camera, failed_seed, render_status, expected_exit
):
    manifest = tmp_path / "input.json"
    manifest.write_text(json.dumps(scene))
    output = tmp_path / "result"
    rooms, render_calls = [], []
    native = SimpleNamespace(stock_bays={})
    env = SimpleNamespace(env=native, reset=rooms.append, close=lambda: None)

    def render(*args, **kwargs):
        render_calls.append(rooms[-1])
        persisted = json.loads((output / "summary.json").read_text())
        assert persisted["rendering"]["status"] == "pending"
        assert [row["seed"] for row in persisted["runs"]] == scene["seeds"][:1]
        if broken_camera:
            raise ImportError("No EGL display")
        return {"room-overview": {}}

    monkeypatch.setattr(
        sys, "argv", ["stock", str(manifest), "--output", str(output), "--view", view]
    )
    monkeypatch.setattr(kitchen_stock, "make_stock_scene", lambda *a: (env, {"sha256": "room"}))
    monkeypatch.setattr(kitchen_stock, "resolve_assets", lambda *_: {})
    monkeypatch.setattr(
        kitchen_stock,
        "inspect_items",
        lambda *a, **kw: {"items": [{"passed": rooms[-1] != failed_seed}]},
    )
    monkeypatch.setattr(kitchen_stock, "inspect_appliance_visibility", lambda *a: {"passed": True})
    monkeypatch.setattr(kitchen_stock, "inspect_door_paths", lambda *a: {})
    monkeypatch.setattr(kitchen_stock, "render_views", render)

    assert kitchen_stock.main() == expected_exit
    receipt = json.loads((output / "summary.json").read_text())
    assert [row["seed"] for row in receipt["runs"]] == rooms == scene["seeds"]
    assert receipt["physics_passed"] is (failed_seed is None)
    assert receipt["rendering"]["status"] == render_status
    assert render_calls == (rooms[:1] if view == "render" else [])
    assert bool(receipt["observer_pins"]) == (render_status == "complete")


def test_observer_pin_points_to_a_visible_pixel():
    import numpy as np

    mujoco = pytest.importorskip("mujoco")
    model = mujoco.MjModel.from_xml_string(
        '<mujoco><worldbody><body name="cup"><geom name="cup_geom" type="sphere" size=".02"/>'
        '</body><body name="plate"><geom name="plate_geom" type="box" size=".2 .2 .02"/>'
        "</body></worldbody></mujoco>"
    )
    image = np.full((12, 12, 2), -1, dtype=np.int32)
    image[3:8, 1:4] = [model.geom("cup_geom").id, mujoco.mjtObj.mjOBJ_GEOM]
    image[3:8, 8:11] = [model.geom("cup_geom").id, mujoco.mjtObj.mjOBJ_GEOM]

    class Object:
        def __init__(self, name):
            self.root_body = name

    got = observer_pins(model, image, {"cup": Object("cup"), "plate": Object("plate")})
    assert set(got) == {"cup"}
    pin = got["cup"]
    assert pin["visible_pixels"] == 30
    assert image[int(12 * pin["y"]), int(12 * pin["x"]), 0] == model.geom("cup_geom").id
