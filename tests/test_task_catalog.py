"""Task inventory distinguishes the sampled teacher, camera operator and proposed contact."""

import json

import pytest

from roboscenario.__main__ import main

pytest.importorskip("roboassets")

from roboscenario import panda_sort, scene_trials, task_catalog


def test_inventory_cli(capsys):
    assert main(["tasks", "--scene", "guest_suite", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    goals = {row["goal"]: row for row in result["panda"] if row["task"] == "sort"}
    assert set(goals) == set(panda_sort.GOALS)
    assert goals[panda_sort.RESERVED]["reserved_in_example"]
    assert goals[panda_sort.RESERVED]["steps"] == 200
    assert goals["red-lift"]["steps"] == 92
    assert goals["still"]["family"] == "hold"
    assert all(r["scene"] == "guest_suite" for r in result["workspace"] + result["candidates"])
    fixtures = {r["component"] for r in result["candidates"] if r["family"] == "joint"}
    assert fixtures and fixtures == {
        r["task"] for r in result["workspace"] if r["family"] == "tracking"
    }
    assert any(r["family"] == "lift" for r in result["candidates"])
    light = task_catalog.catalog(scene="guest_suite", payload_kg=0.0001)
    assert len(light["candidates"]) < len(result["candidates"])
    assert light["workspace"] == result["workspace"]
    with pytest.raises(ValueError, match="Unknown scene"):
        task_catalog.catalog(scene="nonexistent")


def test_workspace_recipe_and_controller_agree():
    rows = task_catalog.catalog(scene="espresso_bar")
    roller = next(r for r in rows["workspace"] if r["family"] == "roller")
    assert all(c["component"] != roller["task"] for c in rows["candidates"])
    for family in ("roller", "inspection"):
        spec = next(r.copy() for r in rows["workspace"] if r["family"] == family)
        del spec["family"]
        instruction = spec.pop("instruction")
        assert scene_trials.execute(**spec)[1] == instruction
    with pytest.raises(ValueError, match="payload"):
        task_catalog.catalog(scene="scara_relays", payload_kg=float("nan"))
