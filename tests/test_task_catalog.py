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
    assert not inventory["candidates"]
    rows = inventory["workspace"]
    assert len(rows) == 306
    assert {r["scene"] for r in rows} == {"home_kitchen"}
    assert {r["task"] for r in rows if r["family"] == "mobile_panda"} == {
        "lift_mug",
        "lift_cup",
        "mug_grinder",
        "cup_grinder",
        "mug_beans",
        *scene_trials.FOOD_GOALS,
        *scene_trials.BOARD_GOALS,
        *scene_trials.counter.GOALS,
        *scene_trials.drive.GOALS,
        *scene_trials.shuttle.GOALS,
        *scene_trials.storage.GOALS,
        *scene_trials.pantry.GOALS,
        *scene_trials.fridge.GOALS,
    }
    assert {r["family"] for r in rows} == {"mobile_panda"}
    (home,) = scene_trials.manipulation_catalog()
    instructions = {r["task"]: r["instruction"] for r in rows}
    assert home["instructions"] == instructions
    assert main(["kitchen", "tasks"]) == 0
    assert json.loads(capsys.readouterr().out) == instructions
    for row in rows:
        assert scene_trials.manipulation_control(row["scene"], row["task"]) == row["control"]
    for old in ("galley_kitchen", "corner_kitchen", "scara_relays", "robot_cafe"):
        with pytest.raises(ValueError, match="Unknown scene"):
            task_catalog.catalog(scene=old)
        with pytest.raises(ValueError):
            scene_trials.manipulation(old)
