import json
from zipfile import ZipFile

import numpy as np
import pytest

from roboscenario.__main__ import main

pytest.importorskip("roboassets")
import roboassets as ra
from roboassets.robot_rooms import APPROACHES, ROOMS

from roboscenario.asset_inputs import (
    MOBILE_ROBOTS,
    approaches,
    charging_station,
    environment_names,
    load_layout,
    mobile_robot,
)
from roboscenario.asset_room import from_environment, from_placements


@pytest.mark.parametrize("name", ROOMS)
def test_native_robot_rooms_keep_authored_instances_and_payloads(name):
    room = from_environment(name, payload_kg=300)
    assert name in environment_names()
    assert len(room.places) == len(ROOMS[name])
    assert room.places[0].bounds[1, 2] == pytest.approx(0)
    assert [
        (p.name, d.name, tuple(i.name for i in items)) for p, d, items in approaches(room)
    ] == list(APPROACHES[name])
    world = room.world()
    assert not any(t.success(world) for t in room.tasks)
    world.step({}, steps=2)
    for robot, dock, payload in approaches(room):
        assert robot.asset.compound and not dock.asset.movable
        assert f"lift_{robot.name}" not in {t.name for t in room.tasks}
        actual = robot.interaction_points(world)["charge"]
        np.testing.assert_allclose(actual, robot.interaction_points()["charge"], atol=0.0005)
        for item in payload:
            assert world.key(item.name + ".body", "position") in world.observe()


def test_import_an_assembly_without_copying_or_renaming_instances():
    places = load_layout("robot_cafe", center=(2, 3, 0), yaw=np.pi / 2)
    room = from_placements("robot_cafe", iter(places))
    ((robot, station, cargo),) = approaches(room)
    assert robot.center == pytest.approx((2.612, 2.915, 0))
    assert [item.name for item in cargo] == ["cup", "cup_2", "berry_tart", "butter_waffle"]
    assert all(a is b for a, b in zip(places, room.places, strict=True))
    with pytest.raises(ValueError, match="Duplicate"):
        from_placements("example", [robot, robot])
    with pytest.raises(ValueError, match="Missing"):
        list(approaches(from_placements("robot_cafe", [robot, station])))
    with pytest.raises(ValueError, match="placements"):
        from_placements("example", [])


@pytest.mark.parametrize("name", MOBILE_ROBOTS)
def test_mobile_models_round_trip_as_native_ggg(name, tmp_path):
    model = mobile_robot(name)
    path = tmp_path / "robot.ggg"
    path.write_bytes(ra.ggg.dumps(model, inline=True))
    assert mobile_robot(path) == model
    assert mobile_robot(model) is model
    with pytest.raises(ValueError):
        charging_station(path)


def test_fixed_dock_requires_both_terminals(tmp_path):
    station = charging_station("vacuum_dock")
    path = tmp_path / "station.ggg"
    path.write_bytes(ra.ggg.dumps(station, inline=True))
    assert charging_station(path) == station
    with pytest.raises(ValueError):
        charging_station(ra.load("table"))
    with pytest.raises(ValueError):
        mobile_robot(path)
    with pytest.raises(ValueError):
        mobile_robot("unknown")


def _archive(path, *, units="metres, radians", asset="cup", names=("cup", "cup_2"), corrupt=False):
    rows = [
        {"asset": asset, "name": name, "center": [i, 1, 0], "yaw": 0.1}
        for i, name in enumerate(names)
    ]
    index = {"units": units, "coordinates": "Z up", "sets": {"cafe": rows}}
    data = ra.ggg.dumps(ra.load("cup", fidelity="L1"), inline=True)
    with ZipFile(path, "w") as out:
        out.writestr("index.json", json.dumps(index))
        out.writestr(f"objects/{asset}.ggg", data[:-10] if corrupt else data)
    return path


def test_kitchen_keeps_left_and_right_cabinet_definitions_separate(tmp_path):
    path = tmp_path / "kitchen.zip"
    rows = []
    with ZipFile(path, "w") as archive:
        for i, side in enumerate(("left", "right", "left")):
            key = f"cabinet_{side}_694mm"
            if i < 2:
                model = ra.create("cabinet", hinge=side, pull_height=0.694)
                archive.writestr(f"objects/{key}.ggg", ra.ggg.dumps(model, inline=True))
            rows.append(
                dict(name=f"unit_{i}", asset="cabinet", object=key, center=[i, 1, 0], yaw=0)
            )
        index = dict(units="metres, radians", coordinates="Z up", sets={"home_kitchen": rows})
        archive.writestr("index.json", json.dumps(index))
    left, right, other_left = load_layout("home_kitchen", archive=path)
    assert left.asset is other_left.asset
    assert left.asset.name == right.asset.name == "cabinet"
    assert left.asset.joints[0].handle[0] > 0 > right.asset.joints[0].handle[0]
    assert right.asset.joints[0].handle[2] == pytest.approx(0.694)


@pytest.mark.parametrize("definition", ["missing", "../cup", None, "different", "corrupt"])
def test_explicit_definition_requires_the_declared_model(tmp_path, definition):
    path = tmp_path / "kitchen.zip"
    row = dict(name="object", asset="cup", object=definition, center=[0, 0, 0], yaw=0)
    index = dict(units="metres, radians", coordinates="Z up", sets={"kitchen": [row]})
    with ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps(index))
        archive.writestr("objects/cup.ggg", ra.ggg.dumps(ra.load("cup"), inline=True))
        archive.writestr("objects/different.ggg", ra.ggg.dumps(ra.load("cabinet"), inline=True))
        archive.writestr("objects/corrupt.ggg", b"missing definition")
    with pytest.raises(ValueError):
        load_layout("kitchen", archive=path)


def test_archive_keeps_the_exact_models_and_composes_poses(tmp_path, capsys):
    path = _archive(tmp_path / "layout.zip")
    room = from_environment("cafe", archive=path, center=(1, 2, 0), yaw=np.pi / 2, payload_kg=1)
    a, b = room.places
    assert a.asset == ra.load("cup", fidelity="L1")
    assert a.asset is b.asset
    assert a.center == pytest.approx((0, 2, 0))
    assert b.center == pytest.approx((0, 3, 0))
    assert b.yaw == pytest.approx(0.1 + np.pi / 2)
    assert [t.name for t in room.tasks] == ["lift_cup", "lift_cup_2"]
    assert main(["room", "--archive", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["environments"] == ["cafe"]
    assert main(["room", "cafe", "--archive", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["placements"] == 2
    assert main(["room", "hotel_robot_lobby"]) == 0
    assert [a["robot"] for a in json.loads(capsys.readouterr().out)["approaches"]] == [
        "concierge_robot"
    ]
    assert main(["room", "delivery_warehouse"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["approaches"][1] == {
        "robot": "floor_scrubber_robot",
        "dock": "service_robot_dock_2",
        "payload": [],
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"units": "mm"},
        {"names": ["dup", "dup"]},
        {"asset": "table"},
        {"corrupt": True},
        {"asset": "../other"},
        {"names": []},
    ],
)
def test_malformed_archive_does_not_fall_back_to_installed_models(tmp_path, bad):
    path = _archive(tmp_path / "layout.zip", **bad)
    with pytest.raises(ValueError):
        load_layout("cafe", archive=path)
    with pytest.raises(ValueError):
        load_layout("robot_cafe", archive=path)
