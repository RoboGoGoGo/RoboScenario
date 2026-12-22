"""Stocked grocery retrieval and legacy milk-only replay requirements."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import fridge
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.cameras import covered, mounts
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station
from roboscenario.kitchen.trials import execute
from roboscenario.sensor_sources import KitchenArm


def test_fridge_plan_and_room():
    home = scene_trials.manipulation("home_kitchen", refrigerated=True)
    spec = plan(100, 1, 0, 0, refrigerated=True)
    validate_plan(spec)
    assert (
        [r["task"] for r in spec["attempts"]]
        == [t["id"] for t in home["tasks"]]
        == list(fridge.goals())
    )
    assert len(spec["attempts"]) == 6
    assert len({r["item"] for r in spec["attempts"]}) == 3
    for task in home["tasks"]:
        assert task["target"] in task["stock"]
        assert set(task["stock"]) <= set(task["payload"])
        assert task["target_m"] == fridge.target(task["landmark"])
    legacy = dict(spec, attempts=spec["attempts"][:2])
    del legacy["stocked"]
    validate_plan(legacy)
    with pytest.raises(ValueError):
        validate_plan(dict(legacy, attempts=legacy["attempts"][:1]))
    del spec["refrigerated"]
    with pytest.raises(ValueError):
        validate_plan(spec)
    for args in (dict(paired=True), dict(ingredients=["tomato"]), dict(mobile=True)):
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, refrigerated=True, **args)
    with pytest.raises(ValueError):
        Station(100, "fetch_milk_left", room="corner_kitchen")


@pytest.mark.parametrize("shelf", ["fruit", "breakfast"])
def test_matching_shelf_starts(shelf):
    spec = plan(101, 1, 0, 0, refrigerated=True, shelf=shelf)
    validate_plan(spec)
    with pytest.raises(ValueError):
        validate_plan(dict(spec, shelf="groceries"))
    with pytest.raises(ValueError):
        plan(101, 1, 0, 0, shelf=shelf)
    home = scene_trials.manipulation("home_kitchen", seed=101, refrigerated=True, shelf=shelf)
    assert home["shelf"] == shelf
    assert [r["task"] for r in spec["attempts"]] == [t["id"] for t in home["tasks"]]
    assert len(home["tasks"]) == 4
    start = Station(101, home["tasks"][0]["id"])
    for task in home["tasks"]:
        station = Station(101, task["id"])
        assert station.initial == start.initial and station.places == start.places
        assert task["target"] in station.items and task["target"] in task["stock"]
        assert set(station.items) <= set(task["payload"])
        assert ("bowl" in station.items) == (shelf == "fruit")
        assert task["target_m"] == fridge.target(station.landmark)


def test_fridge_bowl_requires_contact_and_clearance():
    s = Station(100, "fetch_lime_bowl")
    data = execute(s)
    result = score(s, data)
    assert result["passed"] and result["destination"] == "bowl", result
    assert not score(Station(100, "fetch_lime_right"), data)["passed"]
    missing = np.zeros_like(data["bowl_support_n"])
    assert score(s, dict(data, bowl_support_n=missing))["failure"] == "not_settled_in_bowl"
    raised = data["position"].copy()
    raised[-100:, s.items.index("lime"), 2] += 0.01
    assert score(s, dict(data, position=raised))["failure"] == "not_settled_in_bowl"


@pytest.mark.parametrize("target", list(fridge.LABELS))
def test_visibility_follows_door_then_grocery(target):
    def frame(tick, name):
        return dict(tick=tick, sensors=dict(front=dict(visible_pixels={name: 8})))

    trial = dict(
        outcome=dict(events=dict(opened=25)),
        frames=[frame(0, "refrigerator"), frame(25, target)],
    )
    assert covered(trial, target, list(fridge.GROCERIES.values()))
    trial["frames"][1] = frame(25, "refrigerator")
    assert not covered(trial, target, list(fridge.GROCERIES.values()))


def test_refrigerator_delivery():
    s = Station(100, "fetch_milk_left")
    assert s.cold.asset.name == "refrigerator_column"
    assert s.cold.asset.behavior == "refrigerator"
    assert not any(p.name.startswith("shelf_2") for p in s.cold.asset.parts)
    assert all(site.part != "shelf_2" for site in s.cold.asset.sites)
    legacy = Station(100, "fetch_milk_left", legacy_fridge=True)
    assert legacy.cold.asset.name == "refrigerator"
    assert legacy.cold.asset.joints == s.cold.asset.joints
    data = execute(s)
    o = score(s, data)
    assert o["passed"], o
    assert data["effort"].shape == (s.steps, 12)
    assert data["door_q"][0] == 0 and o["door_deg"] > 50
    assert (np.diff(list(o["events"].values())) > 0).all()
    assert o["travel_m"] > 1 and abs(o["turn_deg"]) == pytest.approx(180, abs=0.5)
    other = Station(100, "fetch_milk_right")
    assert s.initial == other.initial and not score(other, data)["passed"]
    for goal in ("fetch_tomato_right", "fetch_jar_left"):
        alternative = Station(100, goal)
        assert alternative.initial == s.initial and alternative.places == s.places
        assert not score(alternative, data)["passed"]
    bumped = data["position"].copy()
    bumped[-1, 1, 0] += 0.01
    assert score(s, dict(data, position=bumped))["failure"] == "disturbed_salad_tomato"
    for key in ("handle_n", "door_q", "table_support_n", "jaw_n"):
        assert not score(s, {**data, key: np.zeros_like(data[key])})["passed"]
    source = KitchenArm(s, {k: v[[0, -1]] for k, v in data.items()})
    motion = scene_trials.replay_motion(source, 1)
    for key in ["refrigerator.door", "milk_carton.body", source.base.name + ".base"]:
        assert not np.allclose(*motion[key])


@pytest.mark.parametrize("seed, model", list(enumerate(fridge.MODELS, start=100)))
@pytest.mark.parametrize("task", ["fetch_milk_left", "fetch_lime_bowl", "fetch_tin_right"])
def test_refrigerator_layout(seed, model, task):
    s = Station(seed, task)
    name = "refrigerator_" + model
    assert s.cold.asset.name == name
    handles = fridge.handle_layout(model)
    if model in {"french_door", "four_door", "side_by_side", "multi_zone"}:
        assert handles == "paired"
    elif model in {"column", "panel_ready"}:
        assert handles == "right"
    else:
        assert handles == "left"
    assert s.door.name == ("door_right" if model == "side_by_side" else "door")
    assert s.pull.name == s.door.name + "_pull"
    left = model in {"top_freezer", "bottom_freezer", "side_by_side", "retro", "undercounter"}
    assert (s.door.handle[0] < s.door.pivot[0]) == left
    front, *_ = mounts(None, None, mobile=True, refrigerated=True, refrigerator=name)
    assert (front["eye_m"][0] > 0) == left
    assert any(
        part.collision
        and part.name.startswith(("shelf_", "floor_partition"))
        and s.cold.center[2] + part.center[2] + part.half[2] == pytest.approx(s.shelf)
        for part in s.cold.asset.parts
    )
    contents = [place for place in s.places if place.name in s.stock]
    assert len(contents) == len(s.stock) >= 7
    supports = [
        b
        for b in s.cold.asset.parts
        if b.collision and b.name.startswith(("shelf_", "floor_partition"))
    ]
    for grocery in contents:
        assert any(
            abs(grocery.bounds[0, 2] - (s.cold.center[2] + b.center[2] + b.half[2])) < 1e-6
            and np.all(
                abs(np.array(grocery.center[:2]) - s.cold.center[:2] - np.array(b.center[:2]))
                <= b.half[:2]
            )
            for b in supports
        ), grocery.name
    for index, place in enumerate(contents):
        assert (place.bounds[0] >= s.cold.bounds[0]).all()
        assert (place.bounds[1] <= s.cold.bounds[1]).all()
        for other in contents[:index]:
            overlap = np.minimum(place.bounds[1], other.bounds[1]) - np.maximum(
                place.bounds[0], other.bounds[0]
            )
            assert min(overlap) < 1e-6
    for place in s.places:
        if place.name not in (*s.stock, fridge.COLD):
            overlap = np.minimum(s.cold.bounds[1], place.bounds[1]) - np.maximum(
                s.cold.bounds[0], place.bounds[0]
            )
            assert min(overlap) < 1e-6, place.name


def test_recorded_model_takes_precedence_over_seed():
    s = Station(101, "fetch_milk_left", refrigerator="refrigerator_column")
    assert s.cold.asset.name == "refrigerator_column"
    with pytest.raises(ValueError, match="Unknown Home kitchen refrigerator"):
        Station(101, "fetch_milk_left", refrigerator="cabinet")
