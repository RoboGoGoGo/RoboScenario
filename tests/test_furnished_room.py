import json

import numpy as np
import pytest

from roboscenario.__main__ import main

pytest.importorskip("roboassets")
import roboassets as ra

from roboscenario.asset_room import from_environment


@pytest.mark.parametrize("name", ra.ENVIRONMENTS)
def test_loads_the_original_layout_and_scores_initial_state(name):
    room = from_environment(name, payload_kg=0.5)
    assert room.places == ra.place_environment(
        name, **({"robot": "preset"} if hasattr(ra, "robot_setups") else {})
    )
    assert len({t.name for t in room.tasks}) == len(room.tasks)
    assert len({t.component for t in room.tasks}) == len(room.tasks)
    world = room.world()
    assert not any(t.success(world) for t in room.tasks)


def test_payload_limit_filters_only_lift_candidates():
    room = from_environment("studio_apartment")
    assert {t.component: t.unit for t in room.tasks} == {
        "panel_door.leaf": "rad",
        "night_drawers.drawer_0_0": "m",
        "night_drawers.drawer_0_1": "m",
    }
    light = from_environment("studio_apartment", payload_kg=0.5)
    assert light.places == room.places
    weights = {
        p.name: sum(part.mass for part in p.asset.parts) for p in room.places if p.asset.movable
    }
    assert weights["sponge"] < 0.1 < weights["television_remote"] < 0.5 < weights["cutting_board"]
    for limit in (0.1, 0.5):
        limited = from_environment("studio_apartment", payload_kg=limit)
        assert tuple(t for t in limited.tasks if t.field == "q") == room.tasks
        assert {t.name for t in limited.tasks if t.field == "position"} == {
            "lift_" + name for name, mass in weights.items() if mass <= limit
        }
    assert from_environment("delivery_yard", payload_kg=0.5).tasks == ()


def test_lift_threshold_follows_the_placed_body():
    room = from_environment("studio_lounge", center=(2, 3, 0), yaw=np.pi / 2, payload_kg=0.5)
    world = room.world()
    for task in room.tasks:
        if task.field == "position":
            xyz = world.observe()[world.key(task.component, task.field)]
            assert task.goal == pytest.approx(xyz[2] + 0.10)
    assert "television_remote.grip" in room.interaction_points(world)


def test_cli_lists_and_probes_from_matched_starts(capsys):
    assert main(["room"]) == 0
    assert json.loads(capsys.readouterr().out)["environments"] == ["home_kitchen"]
    assert main(["room", "studio_apartment", "--payload-kg", "0.5"]) == 0
    inventory = json.loads(capsys.readouterr().out)
    room = from_environment("studio_apartment", payload_kg=0.5)
    assert inventory["placements"] == len(room.places)
    assert {c["name"] for c in inventory["candidates"]} == {t.name for t in room.tasks}
    joint = "night_drawers.drawer_0_1"
    assert main(["room", "studio_apartment", "--probe", joint, "--effort", "20"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["task"] in inventory["candidates"]
    assert result["initial_q"] == result["rest_q"] == 0
    assert result["method"] == "direct_joint_effort"
    assert result["effort_unit"] == "N"
    assert result["driven_q"] == pytest.approx(0.2835)
    assert result["passed"]


def test_partial_motion_remains_a_failed_probe():
    room = from_environment("studio_lounge")
    result = room.probe("low_credenza.drawer_0_1", effort=20, steps=30)
    assert result["rest_q"] == 0
    assert 0 < result["driven_q"] < result["task"]["goal"]
    assert not result["passed"]


@pytest.mark.parametrize(
    "args",
    [
        ["unknown"],
        ["--payload-kg", "1"],
        ["guest_suite", "--payload-kg", "nan"],
        ["guest_suite", "--payload-kg", "0"],
        ["guest_suite", "--effort", "1"],
        ["guest_suite", "--probe", "night_drawers.drawer_0_0"],
        ["guest_suite", "--probe", "night_drawers.drawer_0_0", "--effort", "inf"],
        ["guest_suite", "--probe", "night_drawers.drawer_0_0", "--effort", "1", "--steps", "0"],
        ["guest_suite", "--probe", "bedside_lamp.body", "--effort", "1"],
    ],
)
def test_invalid_room_requests_do_not_produce_results(args, capsys):
    assert main(["room", *args]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert output.err
