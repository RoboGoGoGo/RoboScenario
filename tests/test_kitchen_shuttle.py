"""Two-surface instructions must be distinguishable from the same physical start."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import shuttle
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station
from roboscenario.kitchen.trials import execute


@pytest.mark.parametrize("pair", shuttle.PAIRS)
def test_shuttle_setup(pair):
    room = scene_trials.manipulation("home_kitchen", ingredients=pair, two_way=True)
    spec = plan(100, 1, 0, 0, ingredients=pair, shuttle=True)
    validate_plan(spec)
    assert room["shuttle"]
    assert [t["id"] for t in room["tasks"]] == [a["task"] for a in spec["attempts"]]
    with pytest.raises(ValueError):
        validate_plan(dict(spec, ingredients=list(reversed(pair))))
    first = Station(100, room["tasks"][0]["id"])
    objects = {p.name: p for p in first.places}
    assert objects[first.items[0]].center[1] > 1
    assert objects[first.items[1]].center[1] < 0
    for task in room["tasks"]:
        station = Station(100, task["id"])
        assert station.initial == first.initial
        assert station.places == first.places
        assert task["shuttle"] and task["target"] == station.item
        assert len(task["stops"]) == (2 if station.landmark == "exchange" else 1)


def test_shuttle_rejects_ambiguous_setups():
    for kw in [dict(ingredients=keys) for keys in (None, ["tin"], ["jar", "egg"], ["egg", "egg"])]:
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, shuttle=True, **kw)
    for key in ("board", "bare", "mobile", "refrigerated", "paired"):
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, ingredients=["jar", "tin"], shuttle=True, **{key: True})
    with pytest.raises(ValueError):
        Station(100, "exchange_jar_tin", ingredients=["tin", "jar"])


def test_shuttle_visibility_follows_each_load():
    items = ["baby_food_jar", "tomato_paste"]

    def frame(tick, index):
        return dict(tick=tick, sensors=dict(front=dict(visible_pixels={items[index]: 8})))

    trial = dict(
        outcome=dict(events=dict(out_lift=25, out_settled=100, back_lift=175)),
        frames=[frame(25 * i, int(i >= 4)) for i in range(9)],
    )
    trial["frames"][4]["sensors"]["front"]["visible_pixels"][items[0]] = 8
    assert covered(trial, items[0], items)
    for i in (1, 5, 8):
        saved = trial["frames"][i]
        trial["frames"][i] = frame(25 * i, int(i < 4))
        assert not covered(trial, items[0], items)
        trial["frames"][i] = saved


def test_exchange_needs_both_trips_and_ordered_release():
    s = Station(100, "exchange_jar_tin")
    data = execute(s)
    result = score(s, data)
    assert result["passed"], result
    assert result["travel_m"] == pytest.approx(1.8, abs=0.01)
    assert abs(result["turn_deg"]) < 0.1
    events = result["events"]
    assert (np.diff(list(events.values())) > 0).all()
    assert [p["item"] for p in result["placements"]] == list(s.items)
    for key in shuttle.goals(s.ingredients):
        if key != s.task:
            assert not score(Station(100, key), data)["passed"]
    grip = data["jaw_n"].copy()
    grip[events["back_departure"], 1] = 0
    assert score(s, dict(data, jaw_n=grip))["failure"] == "lost_during_drive"
    grip = data["jaw_n"].copy()
    grip[events["out_lift"], 1] = 1
    assert score(s, dict(data, jaw_n=grip))["failure"] == "wrong_pickup_order"
    disturbed = data["position"].copy()
    disturbed[events["back_arrival"], 0, 0] += 0.05
    assert not score(s, dict(data, position=disturbed))["passed"]


def test_stack_needs_support_from_the_lower_item():
    s = Station(100, "stack_island_jar_tin")
    data = execute(s)
    assert score(s, data)["passed"]
    missing = np.zeros_like(data["item_support_n"])
    assert score(s, dict(data, item_support_n=missing))["failure"] == "not_settled_at_destination"
