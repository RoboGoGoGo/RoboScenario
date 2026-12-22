"""A handle pull alone never qualifies as a milk delivery."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import fridge
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.cameras import covered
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
        == list(fridge.GOALS)
    )
    del spec["refrigerated"]
    with pytest.raises(ValueError):
        validate_plan(spec)
    for args in (dict(paired=True), dict(ingredients=["tomato"]), dict(mobile=True)):
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, refrigerated=True, **args)
    with pytest.raises(ValueError):
        Station(100, "fetch_milk_left", room="corner_kitchen")


def test_visibility_follows_door_then_milk():
    def frame(tick, name):
        return dict(tick=tick, sensors=dict(front=dict(visible_pixels={name: 8})))

    trial = dict(
        outcome=dict(events=dict(opened=25)),
        frames=[frame(0, "refrigerator"), frame(25, "milk_carton")],
    )
    assert covered(trial, "milk_carton", ["milk_carton"])
    trial["frames"][1] = frame(25, "refrigerator")
    assert not covered(trial, "milk_carton", ["milk_carton"])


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
    for key in ("handle_n", "door_q", "table_support_n", "jaw_n"):
        assert not score(s, {**data, key: np.zeros_like(data[key])})["passed"]
    source = KitchenArm(s, {k: v[[0, -1]] for k, v in data.items()})
    motion = scene_trials.replay_motion(source, 1)
    for key in ["refrigerator.door", "milk_carton.body", source.base.name + ".base"]:
        assert not np.allclose(*motion[key])
