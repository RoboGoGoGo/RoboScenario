"""Multi-object demonstrations keep the same scene through the last placement."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.activities import ACTIVITIES, DINING
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("activity", ACTIVITIES.values(), ids=lambda item: item.name)
def test_activity_targets(activity):
    assert len(activity.moves) >= 2 or len(activity.between) >= 2
    assert len(set(activity.objects)) == 3
    assert tasks.task_steps(activity.name) == activity.steps
    for v, key in enumerate(activity.objects):
        recipe = tasks.shuffle(v, activity.name)
        assert recipe["object"] == key
        setup = tasks.resolve(activity.name, key, v)
        assert setup["transfer"] == activity.name
        if activity in DINING:
            from roboassets.kitchen_plans import PLANS

            assert PLANS[setup["room"]].annex in ("dining", "nook")


@pytest.mark.parametrize(
    "name,seed", [("set_cutlery", 10005), ("serve_bread", 10104), ("set_brunch", 11271)]
)
def test_dining_location(name, seed):
    target = tasks.shuffle(seed, name)["object"]
    s = build_station(seed, **tasks.resolve(name, target, seed))
    assert s.item == s.items[0]
    assert len(s.items) == len(ACTIVITIES[name].moves)
    assert s.torso_locked
    assert s.support in {"dining_table", "table"}
    assert sum(p.asset.name in {"table", "dining_table"} for p in s.places) == 1
    assert len(set(p.name for p in s.places)) == len(s.places)
    table = next(p for p in s.places if p.name == s.support)
    for pos in s.goals:
        assert np.all(pos[:2] > table.bounds[0, :2]) and np.all(pos[:2] < table.bounds[1, :2])
    if name == "set_cutlery":
        assert (s.goals[0] - s.goals[1]) @ s.arm.base.root[:3, 0] > 0.24
