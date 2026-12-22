"""Counterbalanced cup choices, physical negative checks and collection integrity."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import scene_trials
from roboscenario.kitchen.batch import _check_groups, name, plan, validate_plan
from roboscenario.kitchen.dataset import eligible
from roboscenario.kitchen.monitor import Monitor
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.qualification import qualify
from roboscenario.kitchen.station import CHOICES, CUP, CUPS, ITEM, Station
from roboscenario.kitchen.trials import execute
from roboscenario.sensor_sources import KitchenArm


def test_cups_share_the_same_start_and_swap_sides():
    offsets = []
    for seed in (100, 101):
        tasks = [Station(seed, goal) for goal in CHOICES]
        first = tasks[0]
        for s in tasks:
            assert s.initial == first.initial
            assert s.places == first.places
            assert s.items == CUPS
            assert s.steps == 1575
            assert s.item == CHOICES[s.task][0]
            assert s.landmark == CHOICES[s.task][1]
            assert KitchenArm(s, {}).focus == list(CUPS)
        places = {p.name: p for p in first.places}
        offsets.append(
            (places[ITEM].root[:3, 3] - places[CUP].root[:3, 3]) @ first.arm.base.root[:3, 0]
        )
        assert np.sign(offsets[-1]) == (1 if seed % 2 else -1)
        # Object choices immediately diverge. Placement choices split later.
        assert not np.array_equal(tasks[0].moves[0][0], tasks[1].moves[0][0])
        assert np.array_equal(tasks[0].moves[0][0], tasks[2].moves[0][0])
        assert np.linalg.norm(tasks[2].goal - tasks[4].goal) > 0.1


def test_placement_requires_the_requested_cup_and_destination():
    s = Station(100, "mug_grinder")
    data = execute(s)
    assert score(s, data)["passed"]
    for other in CHOICES:
        if other != s.task:
            assert not score(Station(100, other), data)["passed"]
    shifted = data["position"].copy()
    shifted[300, 1, 0] += 0.006
    assert score(s, dict(data, position=shifted))["failure"] == "disturbed_other_cup"
    wrong = data["jaw_n"].copy()
    wrong[300, 1, 1] = 0.2
    assert score(s, dict(data, jaw_n=wrong))["failure"] == "disturbed_other_cup"


def test_paired_plans_keep_comparisons_out_of_export(tmp_path):
    frozen = plan(100, 12, 0, 0, paired=True)
    validate_plan(frozen)
    jobs = frozen["attempts"]
    assert len({name(r) for r in jobs}) == len(jobs) == 84
    assert not any(r["item"] == CUP and r["task"].endswith("beans") for r in jobs)
    (tmp_path / "plan.json").write_text(json.dumps(frozen))
    assert Monitor(tmp_path).jobs == jobs
    rows = [
        dict(
            r, start=str(r["seed"]), group=str(r["seed"]), reset="photo", outcome=dict(passed=True)
        )
        for r in jobs
    ]
    (tmp_path / "index.json").write_text(json.dumps(dict(errors=0, attempts=rows)))
    assert len(list(eligible(tmp_path, include_holds=False))) == 60
    assert len(list(eligible(tmp_path, include_holds=True))) == 72
    rows[1]["reset"] = "different photo"
    with pytest.raises(ValueError, match="observations"):
        _check_groups(rows)
    jobs[0]["item"] = CUP
    with pytest.raises(ValueError, match="split plan"):
        validate_plan(frozen)
    (tmp_path / "plan.json").write_text(json.dumps(plan(100, 11, 1, 0, paired=True)))
    with pytest.raises(ValueError, match="12 Home"):
        qualify(tmp_path)


def test_home_catalog_and_previous_recordings():
    home = scene_trials.manipulation("home_kitchen")
    assert [t["id"] for t in home["tasks"]] == list(CHOICES)
    assert CUP in {p["name"] for p in home["instances"]}
    old = scene_trials.manipulation("home_kitchen", single=True)
    assert [t["id"] for t in old["tasks"]] == ["lift", "place"]
    assert CUP not in {p["name"] for p in old["instances"]}
    assert scene_trials.manipulation_control("home_kitchen", "lift") == "teacher"
    assert scene_trials.manipulation_control("home_kitchen", "cups_hold") is None


def test_two_camera_coverage_requires_both_choices_at_reset():
    from roboscenario.kitchen.cameras import covered

    pixels = {ITEM: 12, CUP: 9}
    trial = dict(
        outcome={"events": {}},
        frames_without_coverage={ITEM: 0, CUP: 3},
        frames=[dict(sensors=dict(front=dict(visible_pixels=pixels)))],
    )
    assert covered(trial, ITEM, CUPS)
    assert not covered(trial, CUP, CUPS)
    pixels[CUP] = 0
    assert not covered(trial, ITEM, CUPS)
