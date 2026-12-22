"""Open storage transfers require physical transport, a stable landing and matched resets."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import storage
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station
from roboscenario.kitchen.trials import execute


@pytest.mark.parametrize("route", sorted(set(storage.PROFILES.values())))
def test_storage_routes(route):
    for pair in storage.PAIRS:
        doc = plan(100, 1, 1, 1, ingredients=pair, storage=route, home_only=True)
        validate_plan(doc)
        goals = storage.goals(route, pair)
        assert len(goals) == 4
        assert [a["task"] for a in doc["attempts"]] == list(goals) * 3
    room = scene_trials.manipulation("home_kitchen", ingredients=pair, transfer=route)
    assert [t["id"] for t in room["tasks"]] == list(goals)
    first, last = (Station(100, key) for key in (goals[0], goals[-1]))
    assert first.initial == last.initial and first.places == last.places
    assert first.item != last.item and first.landmark != last.landmark
    assert first.support + "." + first.door.name in room["start_motion"]
    assert first.mobile and first.arm.base.asset.name == "mobile_panda"
    assert np.allclose(first.goal_position, room["tasks"][0]["target_m"])


def test_disallow_ambiguous_storage():
    for pair in (None, ["jar"], ["egg", "jar"], ["tin", "jar"]):
        with pytest.raises(ValueError):
            plan(0, 1, 0, 0, ingredients=pair, storage="stow_fridge")
    for flag in ("shuttle", "paired", "stacked", "board", "bare", "mobile", "refrigerated"):
        with pytest.raises(ValueError):
            plan(0, 1, 0, 0, ingredients=["jar", "tin"], storage="stow_cabinet", **{flag: True})
    with pytest.raises(ValueError):
        Station(100, "retrieve_drawer_tin_right", room="galley_kitchen")


def test_storage_visibility():
    item = "lime"
    trial = dict(
        outcome=dict(storage="stow_fridge", events=dict(lift=125, settled=225)),
        frames=[
            dict(tick=t, sensors=dict(wrist=dict(visible_pixels={item: 8})))
            for t in range(0, 251, 25)
        ],
    )
    assert covered(trial, item, [item, "plum"])
    trial["frames"][6]["sensors"]["wrist"]["visible_pixels"][item] = 0
    assert not covered(trial, item, [item, "plum"])


def test_retrieve_cabinet_rejects_wrong_item_slot_lost_grip_and_moving_fixture():
    s = Station(100, "retrieve_cabinet_jar_left")
    data = execute(s)
    result = score(s, data)
    assert result["passed"], result
    assert abs(result["turn_deg"]) == pytest.approx(180, abs=0.1)
    assert (np.diff(list(result["events"].values())) > 0).all()
    for key in storage.goals(s.storage, s.ingredients):
        if key != s.task:
            assert not score(Station(100, key), data)["passed"]
    grip = data["jaw_n"].copy()
    grip[result["events"]["turned"], 0] = 0
    assert score(s, dict(data, jaw_n=grip))["failure"] == "lost_during_drive"
    assert score(s, dict(data, door_q=data["door_q"] * 0.7))["failure"] == "compartment_moved"
    assert not score(s, dict(data, island_support_n=data["island_support_n"] * 0))["passed"]


def test_pull_then_retrieve_requires_handle_contact_and_relative_stability():
    station = Station(100, "open_drawer_jar_left")
    data = execute(station)
    result = score(station, data)
    assert result["passed"], result
    events = result["events"]
    assert events["handle"] < events["drawer_open"] < events["lift"]
    assert data["door_q"][0] == 0 and data["door_q"][-1] > 0.37
    assert data["position"][0, 1, 1] - data["position"][-1, 1, 1] > 0.37
    no_handle = dict(data, handle_n=np.zeros_like(data["handle_n"]))
    assert score(station, no_handle)["failure"] == "no_handle_grasp"
    lost = data["handle_n"].copy()
    lost[data["door_q"] > 0.18, 1] = 0
    assert score(station, dict(data, handle_n=lost))["failure"] == "lost_handle"
    moved = data["position"].copy()
    moved[-1, 1, 0] += 0.01
    assert score(station, dict(data, position=moved))["failure"].startswith("disturbed_")


def test_open_drawer_observations_require_both_phases():
    trial = dict(
        outcome=dict(
            storage="open_drawer", events=dict(handle=25, drawer_open=75, lift=250, settled=300)
        ),
        frames=[
            dict(
                tick=t,
                sensors=dict(front=dict(visible_pixels={"drawers" if t < 150 else "lime": 10})),
            )
            for t in range(0, 325, 25)
        ],
    )
    assert covered(trial, "lime", ["lime", "plum"])
    assert not covered(dict(trial, frames=trial["frames"][:4]), "lime", ["lime", "plum"])
    trial["frames"][1]["sensors"]["front"]["visible_pixels"].clear()
    assert not covered(trial, "lime", ["lime", "plum"])
