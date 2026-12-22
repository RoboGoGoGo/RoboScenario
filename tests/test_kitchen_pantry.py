"""Check that counter support, contact sequence and final ordering distinguish pantry goals."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import pantry
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station
from roboscenario.kitchen.trials import execute


@pytest.mark.parametrize("pair", pantry.PAIRS)
def test_matched_stack_plan(pair):
    scene = scene_trials.manipulation("home_kitchen", stacked=True, ingredients=pair)
    spec = plan(100, 1, 0, 0, ingredients=pair, stacked=True)
    validate_plan(spec)
    assert scene["stacked"] and len(scene["tasks"]) == 8
    assert [t["id"] for t in scene["tasks"]] == [a["task"] for a in spec["attempts"]]
    with pytest.raises(ValueError):
        validate_plan(dict(spec, ingredients=list(reversed(pair))))
    first = Station(100, scene["tasks"][0]["id"])
    objects = {p.name: p for p in first.places}
    lower, upper = (objects[key] for key in first.items)
    assert np.allclose(lower.center[:2], upper.center[:2])
    assert lower.bounds[1, 2] == pytest.approx(upper.bounds[0, 2])
    for t in scene["tasks"]:
        s = Station(100, t["id"])
        assert first.initial == s.initial and first.places == s.places
        assert t["stacked"] and t["target"] == upper.name and t["skill"] == s.skill


def test_stack_requires_the_right_pair_and_setup():
    for pair in (None, ["jar"], ["jar", "egg"], ["jar", "jar"]):
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, stacked=True, ingredients=pair)
    for key in ("bare", "board", "shuttle", "mobile", "refrigerated", "paired"):
        with pytest.raises(ValueError):
            plan(100, 1, 0, 0, stacked=True, ingredients=["jar", "tin"], **{key: True})
    with pytest.raises(ValueError):
        Station(100, "invert_jar_left", ingredients=["jar", "tin"])


@pytest.mark.parametrize(
    "task", ["unstack_tin_left", "spread_jar_right", "invert_jar_left", "rebuild_tin_right"]
)
def test_pantry_sequence(task):
    s = Station(100, task)
    data = execute(s)
    result = score(s, data)
    assert result["passed"], result
    events = result["events"]
    assert (np.diff(list(events.values())) > 0).all()
    for key in pantry.goals(s.ingredients):
        if key != task:
            assert not score(Station(100, key), data)["passed"], key
    support = data["item_support_n"].copy()
    support[1:25] = 0
    assert score(s, dict(data, item_support_n=support))["failure"] == "missing_initial_stack"
    early = data["jaw_n"].copy()
    early[events["top_lift"], 0] = 1
    assert not score(s, dict(data, jaw_n=early))["passed"]
    if s.skill == "spread":
        touch = data["jaw_n"].copy()
        touch[events["slide"], 0] = 1
        assert score(s, dict(data, jaw_n=touch))["failure"] == "expected_one_finger_slide"
        surface = data["support_n"].copy()
        surface[events["slide"], 0] = 0
        assert score(s, dict(data, support_n=surface))["failure"] == "lifted_during_slide"
    if s.skill in ("rebuild", "invert"):
        support = data["item_support_n"].copy()
        support[-100:] = 0
        assert not score(s, dict(data, item_support_n=support))["passed"]
    if s.skill == "rebuild":
        grip = data["jaw_n"].copy()
        grip[events["base_settled"] :, 1] = 0
        assert not score(s, dict(data, jaw_n=grip))["passed"]
