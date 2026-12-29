"""Task inventory distinguishes workspace controllers and proposed contact."""

import json

import pytest

from roboscenario.__main__ import main

pytest.importorskip("roboassets")

from roboscenario import scene_trials, task_catalog


def test_inventory_cli(capsys):
    assert main(["tasks", "--diagnostics", "--scene", "home_kitchen", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"workspace", "candidates", "payload_kg"}
    assert all(r["scene"] == "home_kitchen" for r in result["workspace"] + result["candidates"])
    fixtures = {r["component"] for r in result["candidates"] if r["family"] == "joint"}
    assert fixtures and fixtures == {
        r["task"] for r in result["workspace"] if r["family"] == "tracking"
    }
    assert any(r["family"] == "lift" for r in result["candidates"])
    light = task_catalog.catalog(diagnostics=True, scene="home_kitchen", payload_kg=0.0001)
    assert len(light["candidates"]) < len(result["candidates"])
    assert light["workspace"] == result["workspace"]
    with pytest.raises(ValueError, match="Unknown scene"):
        task_catalog.catalog(scene="nonexistent")


def test_workspace_recipe_and_controller_agree():
    rows = {"workspace": [], "candidates": []}
    for group, row in task_catalog._scene_tasks("espresso_bar", 0.5):
        rows[group].append(row)
    roller = next(r for r in rows["workspace"] if r["family"] == "roller")
    assert all(c["component"] != roller["task"] for c in rows["candidates"])
    for family in ("roller", "inspection"):
        spec = next(r.copy() for r in rows["workspace"] if r["family"] == family)
        del spec["family"]
        instruction = spec.pop("instruction")
        assert scene_trials.execute(**spec)[1] == instruction
    with pytest.raises(ValueError, match="payload"):
        task_catalog.catalog(scene="scara_relays", payload_kg=float("nan"))


def test_manipulation_inventory(capsys):
    assert main(["tasks", "--json"]) == 0
    inventory = json.loads(capsys.readouterr().out)
    assert set(inventory["kitchens"]) == set(scene_trials.KITCHENS)
    actions = {row["action"]: row for row in inventory["actions"]}
    assert len(actions) == len(inventory["actions"])
    assert set(actions) == set(scene_trials.manipulation_catalog()[0]["goals"])
    assert actions["open"]["label"] == "Open a drawer"
    assert actions["close"]["label"] == "Close a drawer"
    assert actions["lift"]["label"] == "Lift and hold an object"
    assert actions["put"]["label"] == "Pick up and place an object"
    action, put = actions["lift"], actions["put"]
    assert put["action"] == "put"
    assert len({t["asset"] for t in put["targets"]}) == 10
    assert {t["destination"] for t in put["targets"]} == {
        "saucer",
        "plate",
        "bowl",
        "cutting_board",
    }
    assert action["action"] == "lift"
    assert {t["key"] for t in action["targets"]} == {
        "mug",
        "cup",
        "lime",
        "plum",
        "tomato",
        "egg",
        "pot_lid",
    }
