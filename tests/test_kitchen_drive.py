"""Check contact, odometry and task identity across an island delivery."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import drive
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import FOOD_SETS, Station
from roboscenario.kitchen.trials import execute
from roboscenario.sensor_sources import KitchenArm


def test_delivery_catalog_and_plan():
    tasks = []
    for pair in FOOD_SETS:
        setup = scene_trials.manipulation("home_kitchen", ingredients=pair, mobile=True)
        ids = [t["id"] for t in setup["tasks"]]
        tasks.extend(ids)
        spec = plan(100, 1, 0, 0, ingredients=pair, mobile=True)
        validate_plan(spec)
        assert [a["task"] for a in spec["attempts"]] == ids
        assert all(
            t["delivery"] and t["target_m"] == drive.target(t["landmark"]) for t in setup["tasks"]
        )
        del spec["mobile"]
        with pytest.raises(ValueError):
            validate_plan(spec)
    assert set(tasks) == set(drive.GOALS) and len(tasks) == 8
    for kwargs in (
        {},
        dict(ingredients=["jar"]),
        dict(ingredients=["egg"], board=True),
        dict(ingredients=["lime"], bare=True),
    ):
        with pytest.raises(ValueError):
            plan(7, 1, 0, 0, mobile=True, **kwargs)
    with pytest.raises(ValueError):
        Station(100, "deliver_tomato_cup", room="corner_kitchen")


def test_held_delivery_and_release():
    s = Station(100, "deliver_tomato_cup")
    data = execute(s)
    result = score(s, data)
    assert result["passed"], result
    assert result["travel_m"] == pytest.approx(0.90, abs=0.005)
    assert result["turn_deg"] == pytest.approx(180, abs=0.1)
    assert result["final_delta_m"][1] < -2
    assert data["effort"].shape == (3625, 12)
    assert list(result["events"]) == ["lift", "backed_away", "turned", "arrived", "settled"]
    assert (np.diff(list(result["events"].values())) > 0).all()
    other = Station(100, "deliver_tomato_bowl")
    assert s.initial == other.initial
    assert not score(other, data)["passed"]
    for key, error in (
        ("q", "inconsistent_wheel_motion"),
        ("effort", "inconsistent_wheel_motion"),
        ("jaw_n", "lost_during_drive"),
        ("island_support_n", "not_settled_on_island"),
    ):
        modified = data[key].copy()
        if key == "jaw_n":
            modified[1800, 0] = 0
        elif key == "island_support_n":
            modified[:] = 0
        else:
            modified[:, :2] = 0
        assert score(s, {**data, key: modified})["failure"] == error
    source = KitchenArm(s, {k: v[[0, -1]] for k, v in data.items()})
    poses = scene_trials.replay_motion(source, 1)[source.base.name + ".base"]
    assert not np.allclose(*poses)
