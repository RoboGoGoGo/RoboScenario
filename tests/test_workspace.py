"""Test browser-facing tasks against native physical and kinematic outcomes."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.asset_inputs import environment_names
from roboscenario.asset_room import from_environment
from roboscenario.workspace import (
    BENCH,
    catalog,
    describe,
    diagnostic_catalog,
    run_trial,
)


def _links(scene):
    return {f"{p['name']}.{link}": p["pose"] for p in scene["instances"] for link in p["links"]}


def _check_motion(scene, report, samples):
    json.dumps(report, allow_nan=False)
    start = _links(scene)
    for name, poses in report["motion"].items():
        assert len(poses) == samples
        np.testing.assert_allclose(poses[0], start[name], atol=1e-8)
        rotation = np.asarray(poses).reshape(-1, 3, 4)[:, :, :3]
        np.testing.assert_allclose(np.linalg.det(rotation), 1, atol=1e-7)


def test_all_catalog_scenes_resolve_to_real_placements_and_tasks():
    from roboassets.kitchen_design import TEMPLATES

    from roboscenario.tasks import catalog as task_catalog

    kitchens = catalog()
    actions = {task["action"] for task in task_catalog()}
    assert {
        "lift",
        "put",
        "open",
        "close",
        "open_cabinet",
        "close_cabinet",
        "uncover_pot",
    } <= actions
    assert {row["id"] for row in kitchens} == set(TEMPLATES)
    for row in kitchens:
        assert row["tasks"] == len(row["goals"]) == len(actions)
        assert set(row["goals"]) == actions
    rows = diagnostic_catalog()
    assert {r["id"] for r in rows} == {*environment_names(), BENCH}
    for row in rows:
        scene = describe(row["id"])
        json.dumps(scene, allow_nan=False)
        assert row["objects"] == len({p["name"] for p in scene["instances"]})
        assert row["tasks"] == len({t["id"] for t in scene["tasks"]})
        assert all(p["links"] for p in scene["instances"])
        for t in scene["tasks"]:
            assert t["subject"] in {p["name"] for p in scene["instances"]}
            if t["kind"] == "fixture":
                assert t["id"] in _links(scene)


def test_cafe_uses_measured_outcomes_and_all_payloads():
    scene = describe("robot_cafe")
    task = scene["tasks"][0]
    assert task["goal"] == "dock"
    for mode, error in [("reference", 0.0), ("short", 0.05)]:
        run = run_trial("robot_cafe", task["id"], mode)
        _check_motion(scene, run, 81)
        assert run["outcome"]["passed"] is (error == 0.0)
        assert run["outcome"]["error_m"] == pytest.approx(error)
        assert run["dt_s"] is None
        assert len(run["motion"]) == 1 + len(task["payload"]) == 5
        for poses in run["motion"].values():
            assert poses[-1][7] - poses[0][7] == pytest.approx(task["distance_m"] - error)


def test_distinct_robot_bindings_and_counterfactual_commands():
    scene = describe("delivery_warehouse")
    waits = [t for t in scene["tasks"] if t["goal"] == "wait"]
    assert len(waits) == 2
    for task in waits:
        run = run_trial(scene["id"], task["id"], "dock")
        assert run["outcome"]["failure"] == "overshot_wait"
        moving = {task["subject"], *task["payload"]}
        assert set(run["motion"]) == {name + ".body" for name in moving}


def test_room_uses_the_catalog_profiles_for_robots_and_furniture():
    room = describe("studio_apartment")
    robot = next(p for p in room["instances"] if p["model"] == "rg_mobile_duo")
    assert any(len(p["size"]) == 2 for p in robot["links"]["body"])
    entry = describe("apartment_entry")
    plant = next(p for p in entry["instances"] if p["model"] == "potted_rubber_tree")
    leaves = [p for p in plant["links"]["body"] if p["ellipsoid"]]
    assert leaves and all(len(p["size"]) == 3 for p in leaves)


def test_joint_motion_is_recorded_in_the_placed_coordinate_frame():
    name = "studio_lounge"
    joint = "low_credenza.drawer_0_1"
    run = run_trial(name, joint, 20)
    _check_motion(describe(name), run, 151)
    actual = run["outcome"].copy()
    assert actual["passed"] is True
    assert actual["rest_q"] < actual["task"]["goal"] <= actual["driven_q"]
    q = actual.pop("q")
    assert q[0] == actual["initial_q"] and q[-1] == actual["driven_q"]
    assert actual.pop("dt_s") == run["dt_s"] == 0.002
    assert actual == from_environment(name).probe(joint, effort=20)
    poses = np.asarray(run["motion"][joint])
    np.testing.assert_allclose(
        np.linalg.norm(poses[:, 3::4] - poses[0, 3::4], axis=1), q, atol=1e-8
    )


def test_relay_reports_real_arm_and_free_body_motion():
    run = run_trial(BENCH, "left-right", "reference")
    _check_motion(describe(BENCH), run, 266)
    assert run["outcome"]["passed"]
    assert set(run["motion"]) >= {"left.body", "right.body", "scara_pick_robot.wrist"}
    assert len(run["motion"]) == 8
    assert run["stride"] * run["dt_s"] == 0.02
    z = np.asarray(run["motion"]["left.body"])[:, 11]
    assert max(z) - z[0] > 0.08


@pytest.mark.parametrize(
    "request_data",
    [
        ("../../workspace", "hold", "reference"),
        ("robot_cafe", "vacuum_robot.dock", "reference"),
        ("robot_cafe", "tray_service_robot.hold", "short"),
        ("studio_apartment", "panel_door.leaf", True),
        ("studio_apartment", "panel_door.leaf", np.inf),
        ("studio_apartment", "panel_door.leaf", -0.1),
        (BENCH, "hold", "weak"),
        (BENCH, ["hold"], "reference"),
        ("delivery_yard", "invented", 1),
    ],
)
def test_no_unknown_scenes_tasks_or_controls(request_data):
    with pytest.raises(ValueError):
        run_trial(*request_data)
