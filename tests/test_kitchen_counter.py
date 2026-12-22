"""Open counter skills must be distinguishable from a trajectory and contacts."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import counter
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station, food_goals
from roboscenario.kitchen.trials import execute


def test_catalog_and_replay_plan():
    tasks = []
    for pair in counter.SETS:
        setup = scene_trials.manipulation("home_kitchen", ingredients=pair, bare=True)
        ids = [t["id"] for t in setup["tasks"]]
        tasks.extend(ids)
        spec = plan(100, 1, 0, 0, ingredients=pair, bare=True)
        validate_plan(spec)
        assert [a["task"] for a in spec["attempts"]] == ids
        assert all(Station(100, key).ingredients == pair for key in ids)
        del spec["bare"]
        with pytest.raises(ValueError):
            validate_plan(spec)
    assert set(tasks) == set(counter.GOALS) and len(tasks) == 26
    assert food_goals(["jar"], bare=True) == ("slide_jar", "carry_jar", "show_jar")
    assert len(food_goals(["egg", "tin"], bare=True)) == 8
    for kwargs in (
        dict(board=True, bare=True, ingredients=["egg"]),
        dict(bare=True),
        dict(ingredients=["jar"]),
    ):
        with pytest.raises(ValueError):
            plan(7, 1, 0, 0, **kwargs)
    with pytest.raises(ValueError):
        Station(100, "stack_jar", ingredients=["jar", "egg"])
    with pytest.raises(ValueError):
        Station(100, "swap_lime", room="corner_kitchen")


@pytest.mark.parametrize("goal", ["slide_tomato", "show_egg", "swap_lime", "stack_tin"])
def test_same_reset_with_different_contact_requirements(goal):
    station = Station(100, goal)
    data = execute(station)
    result = score(station, data)
    assert result["passed"], result
    for alternative in counter.goals(station.ingredients):
        if goal == alternative:
            continue
        other = Station(100, alternative)
        assert station.initial == other.initial and station.places == other.places
        assert not score(other, data)["passed"], alternative
    if station.skill == "slide":
        no_support = data["support_n"].copy()
        no_support[600, 0] = 0
        assert not score(station, dict(data, support_n=no_support))["passed"]
        assert not score(station, dict(data, jaw_n=np.zeros_like(data["jaw_n"])))["passed"]
    if station.skill == "show":
        assert not score(station, dict(data, velocity=np.ones_like(data["velocity"])))["passed"]
    if station.skill == "stack":
        assert not score(station, dict(data, item_support_n=np.zeros_like(data["item_support_n"])))[
            "passed"
        ]
    if station.skill == "swap":
        assert (
            result["events"]["lime_settled"]
            < result["events"]["plum_lift"]
            < result["events"]["return_lime_lift"]
        )
        jaw = data["jaw_n"].copy()
        jaw[300, 1] = 1.0
        assert score(station, dict(data, jaw_n=jaw))["failure"] == "wrong_order"
