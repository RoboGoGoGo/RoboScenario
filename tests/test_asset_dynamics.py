from dataclasses import replace
from zipfile import ZipFile

import pytest

pytest.importorskip("roboassets")
import roboassets as ra

from roboscenario.asset_room import from_environment, from_placements, generate

pytestmark = pytest.mark.skipif(
    not hasattr(ra, "save_layout"), reason="Requires native layout writer"
)


def test_same_catalog_name_different_physics(tmp_path):
    light = ra.simulation_asset("nalgene_2104_0016")
    heavy = ra.apply_material(light, ra.Material("polymer", ra.Reading(0.3)), mass=ra.Reading(0.33))
    places = (
        ra.Place("light", light, (0, 0, 1)),
        ra.Place("heavy", heavy, (1, 0, 1)),
        ra.Place("spare", heavy, (2, 0, 1)),
    )
    path = tmp_path / "bench.zip"
    ra.save_layout(path, "bench", places)
    with ZipFile(path) as archive:
        assert len([key for key in archive.namelist() if key.endswith(".ggg")]) == 2
    room = from_environment("bench", archive=path, payload_kg=0.2)
    assert room.places == places
    assert room.places[1].asset is room.places[2].asset
    assert [t.name for t in room.tasks] == ["lift_light"]
    world = room.world()
    assert world.model_id == from_placements("bench", places).world().model_id
    state = world.step({"forces": [[1, 0, 0], [1, 0, 0], [0, 0, 0]]}, steps=20)
    for p, mass in zip(places, (0.066, 0.33, None), strict=True):
        vx = state[world.key(p.name + ".body", "velocity")][0]
        assert vx == pytest.approx(0 if mass is None else 20 * world.dt / mass)
    assert world.reset()[world.key("heavy.body", "velocity")][0] == 0


def test_drive_follows_asset_and_each_instance_has_its_own_state(tmp_path):
    fan = ra.simulation_asset("cooling_fan")
    low = replace(fan, drive=replace(fan.drive, watts=fan.drive.watts / 2))
    path = tmp_path / "fans.zip"
    ra.save_layout(
        path,
        "fans",
        [ra.Place("a", fan), ra.Place("b", low, (1, 0, 0)), ra.Place("c", fan, (2, 0, 0))],
    )
    world = from_environment("fans", archive=path).world()
    controls = {world.key(i + ".control", "effort"): 4 for i in ("a", "b")}
    state = world.step(controls, steps=40)
    assert state[world.key("a.load", "current")] > state[world.key("b.load", "current")] > 0
    assert state[world.key("c.load", "current")] == 0


def test_named_fixture_and_explicit_override():
    passive = ra.load("cooling_fan")
    room = generate(1, fixtures={"cold": "cooling_fan", "bank": passive})
    placed = {p.name: p.asset for p in room.furniture}
    assert placed["bank"] is passive
    assert placed["cold"].drive.kind == "motor"
    world = room.world()
    current = world.key("cold.load", "current")
    assert world.step({world.key("cold.control", "effort"): 4}, steps=40)[current] > 0


def test_cafe_keeps_functional_appliances_and_payloads(tmp_path):
    cafe = from_environment("robot_cafe", payload_kg=0.5)
    path = tmp_path / "cafe.zip"
    ra.save_layout(path, cafe.name, cafe.places)
    restored = from_environment(cafe.name, archive=path, payload_kg=0.5)
    assert restored == cafe
    assert restored.world().model_id == cafe.world().model_id
    assert (
        next(p.asset for p in restored.places if p.name == "espresso_machine").drive.kind == "pump"
    )


def test_layout_detects_replaced_definition(tmp_path):
    original = tmp_path / "original.zip"
    altered = tmp_path / "altered.zip"
    fan = ra.load("cooling_fan", fidelity="L2")
    ra.save_layout(original, "demo", [ra.Place("device", fan)])
    saved = from_environment("demo", archive=original).places[0].asset
    assert saved == ra.bind_dynamics(fan)
    other = replace(saved, drive=replace(saved.drive, watts=saved.drive.watts * 2))
    with ZipFile(original) as source, ZipFile(altered, "x") as target:
        target.writestr("index.json", source.read("index.json"))
        target.writestr("objects/cooling_fan.ggg", ra.ggg.dumps(other, inline=True))
    with pytest.raises(ValueError, match="definition mismatch"):
        from_environment("demo", archive=altered)


def test_mount_from_archive_preserves_payload_and_robot_frame(tmp_path):
    from roboscenario.scara import DT, RelayBench

    bench = RelayBench()
    arm = replace(bench.arm.base, name="picker")
    path = tmp_path / "relay.zip"
    ra.save_layout(path, "relay", [bench.table, arm, *bench.objects])
    room = from_environment("relay", archive=path)
    session = room.mount_arm("picker", dt=DT, iterations=24)
    assert session.arm.base == arm
    assert session.world.state_dict() == bench.initial
    moved = from_environment("relay", archive=path, center=(1, 2, 0), yaw=0.5)
    mounted = moved.mount_arm("picker", pose="lift")
    assert mounted.arm.base == moved.places[1]
    assert mounted.world.observe()["arm.q"] == pytest.approx(bench.arm.coordinates("lift"))
    modified = replace(arm, asset=replace(arm.asset, sites=(), sensors=()))
    with pytest.raises(ValueError, match="differs"):
        from_placements("modified", [modified, *bench.objects]).mount_arm("picker")
