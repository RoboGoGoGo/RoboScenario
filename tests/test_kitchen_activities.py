"""Multi-trip goals must preserve earlier deliveries in the same simulation."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import scene_trials
from roboscenario.kitchen import activities, batch, fruit_bowl, storage
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.monitor import MAX_PAIRS
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import Station
from roboscenario.kitchen.trials import execute


def test_campaign_covers_each_new_command_once_per_start(tmp_path):
    planned = list(activities.plans(tmp_path / "run", 101, 1, 1, 1))
    targets = set(fruit_bowl.MEALS) | {
        k for k, route in storage.PROFILES.items() if route.split("_")[0] in storage.ROUTES
    }
    assert len(planned) == 35 and len(targets) == 131
    for split in ("train", "validation", "test"):
        rows = [
            row["task"] for _, spec in planned for row in spec["attempts"] if row["split"] == split
        ]
        assert len(rows) == len(set(rows)) and set(rows) == targets
    for root, spec in planned:
        batch.validate_plan(spec)
        assert activities.status(root, spec) == ("queued", 0, 0)
        assert not root.exists()
    root, spec = planned[0]
    root.mkdir()
    (root / "plan.json").write_text(json.dumps(spec))
    assert activities.status(root, spec) == ("incomplete", 0, 0)
    with pytest.raises(ValueError, match="Changed plan"):
        activities.status(root, dict(spec, train=3))


@pytest.mark.parametrize("shelf", ["fruit_bowl", "salad_bowl", "breakfast_table"])
def test_meal_catalog_has_three_graspable_items_and_a_supported_bowl(shelf):
    (row,) = batch.plan(103, 1, 0, 0, refrigerated=True, shelf=shelf)["attempts"]
    doc = scene_trials.manipulation("home_kitchen", refrigerated=True, shelf=shelf, seed=103)
    (task,) = doc["tasks"]
    s = Station(103, row["task"])
    items = {p.name: p for p in s.places}
    assert task["id"] == s.task and set(task["meal"]) <= set(s.stock)
    assert s.cold.asset.name == fruit_bowl.MODEL
    assert len(task["meal"]) == 3 and s.steps % 25 == 0 and s.steps // 25 <= MAX_PAIRS
    assert np.allclose(items["bowl"].center, task["target_m"])
    assert np.all(items["bowl"].bounds[0, :2] >= s.destination_bounds[0, :2])
    assert np.all(items["bowl"].bounds[1, :2] <= s.destination_bounds[1, :2])
    for name in task["meal"]:
        assert np.ptp(items[name].bounds[:, 0]) < 0.08
    with pytest.raises(ValueError, match="column"):
        Station(103, s.task, refrigerator="refrigerator_retro")


def test_each_trip_needs_visibility():
    def frame(tick, name):
        return dict(tick=tick, sensors=dict(front=dict(visible_pixels={name: 8, "bowl": 12})))

    events = dict(handle=0, opened=25, regrasp=500, closed=525)
    frames = [frame(0, "refrigerator")]
    for n, item in enumerate(fruit_bowl.MEALS[fruit_bowl.TASK]):
        t = 125 + 150 * n
        events.update({item + "_lift": t, item + "_arrived": t + 5, item + "_settled": t + 25})
        frames.extend([frame(t, item), frame(t + 25, item)])
    frames.append(frame(500, "refrigerator"))
    trial = dict(outcome=dict(activity=fruit_bowl.TASK, events=events), frames=frames)
    assert covered(trial, "lime", [])
    for i in range(len(frames)):
        old = frames[i]
        frames[i] = frame(old["tick"], "other")
        assert not covered(trial, "lime", [])
        frames[i] = old
    assert not covered(dict(outcome=dict(passed=False)), "lime", [])


def test_storage_swap_checks_order_destination_and_retention():
    s = Station(100, "organize_fridge_jar_right")
    assert s.steps // 25 <= MAX_PAIRS
    data = execute(s)
    out = score(s, data)
    assert out["passed"] and "trip_4_settled" in out["events"], out
    for task in storage.goals(s.storage, s.ingredients):
        if task != s.task:
            other = Station(s.seed, task)
            assert s.initial == other.initial and not score(other, data)["passed"]
    shifted = data["position"].copy()
    shifted[-50:, 0, 0] += 0.10
    assert not score(s, dict(data, position=shifted))["passed"]


def test_prepare_bowl_needs_all_trips_and_contact_closure():
    s = Station(100, fruit_bowl.TASK)
    data = execute(s)
    out = score(s, data)
    assert out["passed"], out
    events = out["events"]
    assert events["apple_returned"] < events["regrasp"] < events["closed"]
    for name in fruit_bowl.MEALS[s.task]:
        support = data["bowl_support_n"].copy()
        support[-100:, s.items.index(name)] = 0
        assert not score(s, dict(data, bowl_support_n=support))["passed"]
        grip = data["jaw_n"].copy()
        grip[events[name + "_extracted"], s.items.index(name)] = 0
        assert not score(s, dict(data, jaw_n=grip))["passed"]
    handle = data["handle_n"].copy()
    handle[events["apple_returned"] :] = 0
    assert score(s, dict(data, handle_n=handle))["failure"] == "no_handle_regrasp"
    door = data["door_q"].copy()
    door[-50:] = 1
    assert score(s, dict(data, door_q=door))["failure"] == "door_not_closed"


def test_seed_changes_match_shelf_markers_and_pickup_order():
    orders = set()
    for seed in range(100, 104):
        doc = scene_trials.manipulation(
            "home_kitchen", refrigerated=True, shelf="fruit_bowl", seed=seed
        )
        order = tuple(doc["tasks"][0]["meal"])
        assert order == fruit_bowl.pickup_order(fruit_bowl.TASK, seed)
        orders.add(order)
    assert len(orders) == 4
    for seed in (100, 101):
        doc = scene_trials.manipulation(
            "home_kitchen", transfer="clear_fridge", ingredients=("lime", "plum"), seed=seed
        )
        for task in doc["tasks"]:
            a, b = task["trips"]
            assert task["target_m"] == a["target_m"]
            assert (a["target_m"][2] != b["target_m"][2]) == bool(seed % 2)
    assert storage.positions("stow_fridge", 100) == storage.positions("stow_fridge", 101)


def test_status_uses_saved_splits_without_altering_collection(tmp_path, monkeypatch, capsys):
    prefix = tmp_path / "coverage"
    root, spec = next(activities.plans(prefix, 8100, 2, 2, 2))
    root.mkdir()
    (root / "plan.json").write_text(json.dumps(spec))
    for job in spec["attempts"][:3]:
        folder = root / batch.name(job)
        (folder / "source").mkdir(parents=True)
        passed = job["seed"] == 8100
        (folder / "source/manifest.json").write_text(
            json.dumps(dict(outcome=dict(passed=passed, failure=None if passed else "no_lift")))
        )
        if passed:
            (folder / "sensors").mkdir()
            (folder / "sensors/manifest.json").write_text("{}")
    monkeypatch.setattr("sys.argv", ["activities", str(prefix), "--status"])
    activities.main()
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert report["planned"] == 786 and report["recorded"] == 1
    assert [r["planned"] for r in report["splits"].values()] == [262] * 3
    assert report["splits"]["train"]["verified"] == 1
    assert report["splits"]["validation"]["failed"] == 1
    assert report["failure_reasons"] == {"no_lift": 2}
    assert list(tmp_path.iterdir()) == [root]
    monkeypatch.setattr("sys.argv", ["activities", str(prefix), "--status", "--train", "1"])
    with pytest.raises(ValueError, match="Changed plan"):
        activities.main()
