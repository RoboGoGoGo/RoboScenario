"""Changing Home kitchen objects preserves the reset and the physical acceptance rules."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import scene_trials
from roboscenario.kitchen.batch import plan, validate_plan
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import INGREDIENTS, Station, food_goals
from roboscenario.kitchen.trials import collect, execute, replay


@pytest.mark.parametrize(
    "items", [["tomato", "egg"], ["plum", "lime"], ["egg"], ["lime", "tomato"]]
)
def test_worktop_choices(items):
    scene = scene_trials.manipulation("home_kitchen", ingredients=items)
    names = [o["name"] for o in scene["instances"]]
    assert names.count("bowl") == 1 and "cortado_mug" not in names
    assert all(names.count(INGREDIENTS[k]) == 1 for k in items)
    goals = food_goals(items)
    assert tuple(t["id"] for t in scene["tasks"]) == goals
    stations = [Station(101, key, ingredients=items) for key in goals]
    assert all(
        s.initial == stations[0].initial and s.places == stations[0].places for s in stations
    )
    spec = plan(100, 2, 0, 0, ingredients=items)
    validate_plan(spec)
    assert len(spec["attempts"]) == 4 * len(items)
    assert {row["room"] for row in spec["attempts"]} == {"home_kitchen"}
    spec["attempts"][0]["item"] = "bowl"
    with pytest.raises(ValueError):
        validate_plan(spec)


@pytest.mark.parametrize(
    "items", [[], ["bowl"], ["egg", "egg"], ["egg", "lime", "tomato"], "egg", ["tomato", 42]]
)
def test_invalid_ingredients(items):
    with pytest.raises(ValueError):
        plan(0, 1, 0, 0, ingredients=items)


def test_home_only():
    with pytest.raises(ValueError):
        Station(7, "egg_bowl", room="galley_kitchen")
    with pytest.raises(ValueError):
        Station(7, "egg_bowl", ingredients=["tomato"])
    assert {r["room"] for r in plan(0, 1, 1, 0, ingredients=["egg"])["attempts"]} == {
        "home_kitchen"
    }
    with pytest.raises(ValueError):
        plan(0, 1, 0, 0, paired=True, ingredients=["egg"])


def test_bowl_requires_release_support_and_still_bystander(tmp_path):
    folder = tmp_path / "trial"
    info = collect(folder, seed=100, task="egg_bowl", ingredients=["tomato", "egg"])
    station, saved, data = replay(folder)
    assert saved == info and saved["outcome"]["passed"]
    assert saved["items"] == ["salad_tomato", "egg", "bowl"]
    for alternative in ("lift_egg", "lift_tomato", "tomato_bowl"):
        assert not score(Station(100, alternative), data)["passed"]
    unsupported = dict(data, bowl_support_n=np.zeros_like(data["bowl_support_n"]))
    assert score(station, unsupported)["failure"] == "not_settled_at_destination"
    moved = data["position"].copy()
    moved[500, 0, 0] += 0.01
    assert score(station, dict(data, position=moved))["failure"] == "disturbed_salad_tomato"
    moved = data["position"].copy()
    moved[-25:, 1, 0] += 0.03
    assert not score(station, dict(data, position=moved))["passed"]
    jaw = data["jaw_n"].copy()
    jaw[-1, 1] = 1
    assert not score(station, dict(data, jaw_n=jaw))["passed"]


def test_one_tomato():
    station = Station(101, "lift_tomato", ingredients=["tomato"])
    assert score(station, execute(station))["passed"]


def test_food_cli_defaults_to_home_and_monitor_tracks_items(tmp_path, monkeypatch):
    import json

    from roboscenario.kitchen import batch, cli
    from roboscenario.kitchen.monitor import Batches

    def capture(root, protocol, workers):
        (root / "plan.json").write_text(json.dumps(protocol))

    root = tmp_path / "food"
    root.mkdir()
    monkeypatch.setattr(batch, "run", capture)
    assert cli.main(["batch", str(root), "--first-seed", "42", "--ingredients", "egg"]) == 0
    (root / ".collection-paused").touch()
    batches = Batches(tmp_path)
    (entry,) = batches.catalog()
    assert entry["ingredients"] == ["egg"] and entry["rooms"] == ["home_kitchen"]
    assert entry["first_seed"] == 42 and entry["paused"]
    assert batches.request("/api/batches/" + entry["id"] + "/status")["stage"] == "paused"
