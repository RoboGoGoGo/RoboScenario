"""Board placements and ordered transfers share a reset, never a success label."""

import json

import pytest

pytest.importorskip("roboassets")

from roboscenario import scene_trials
from roboscenario.kitchen import batch, cli
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.monitor import Batches
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import BOARD_GOALS, BOARD_SETS, Station, food_goals
from roboscenario.kitchen.trials import execute


def test_board_catalog():
    tasks = set()
    for pair in BOARD_SETS:
        goals = food_goals(pair, board=True)
        assert len(goals) == 6
        assert goals == food_goals(pair[::-1], board=True)
        tasks.update(goals)
        setup = scene_trials.manipulation("home_kitchen", ingredients=pair, board=True)
        assert tuple(t["id"] for t in setup["tasks"]) == goals
        assert [p["name"] for p in setup["instances"]].count("cutting_board") == 1
        stations = [Station(100, g, ingredients=pair) for g in goals]
        assert all(
            s.places == stations[0].places and s.initial == stations[0].initial for s in stations
        )
    assert tasks == set(BOARD_GOALS) and len(tasks) == 20
    with pytest.raises(ValueError):
        Station(100, "egg_then_lime", ingredients=["egg"])
    with pytest.raises(ValueError):
        Station(100, "egg_board_left", room="corner_kitchen")
    with pytest.raises(ValueError):
        batch.plan(100, 1, 0, 0, board=True)


def test_board_sequence():
    station = Station(100, "tomato_then_egg")
    data = execute(station)
    outcome = score(station, data)
    assert outcome["passed"]
    assert outcome["events"]["salad_tomato_settled"] < outcome["events"]["egg_lift"]
    assert score(Station(100, "egg_then_tomato"), data)["failure"] == "wrong_order"
    assert score(Station(100, "tomato_board_left"), data)["failure"] == "disturbed_egg"
    support = data["board_support_n"].copy()
    support[-1, 1] = 0
    assert not score(station, dict(data, board_support_n=support))["passed"]
    moved = data["position"].copy()
    moved[2400, 0, 0] += 0.01
    assert score(station, dict(data, position=moved))["failure"] == "disturbed_salad_tomato"
    trial = dict(outcome=outcome, frames_without_coverage={"salad_tomato": 0, "egg": 1})
    assert not covered(trial, station.item, station.items)


def test_single_board_item():
    station = Station(101, "lime_board_right", ingredients=["lime"])
    data = execute(station)
    assert score(station, data)["passed"]
    assert not score(Station(101, "lime_board_left", ingredients=["lime"]), data)["passed"]


def test_board_batch(tmp_path, monkeypatch):
    def capture(root, protocol, workers):
        batch.validate_plan(protocol)
        assert len(protocol["attempts"]) == 6
        (root / "plan.json").write_text(json.dumps(protocol))

    root = tmp_path / "food"
    root.mkdir()
    monkeypatch.setattr(batch, "run", capture)
    assert (
        cli.main(
            [
                "batch",
                str(root),
                "--first-seed",
                "100",
                "--ingredients",
                "tomato",
                "plum",
                "--board",
            ]
        )
        == 0
    )
    (entry,) = Batches(tmp_path).catalog()
    assert entry["board"] and entry["ingredients"] == ["tomato", "plum"]
