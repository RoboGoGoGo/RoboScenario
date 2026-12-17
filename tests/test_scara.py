import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.scara import GOALS, STEPS, RelayBench, score


@pytest.fixture(scope="module")
def bench():
    return RelayBench()


@pytest.fixture(scope="module")
def transfer(bench):
    return bench.execute("right-left")


def test_transfer_succeeds_through_contact_and_respects_robot_limits(bench, transfer):
    result, data = transfer
    model = bench.arm.physics
    assert result["passed"]
    assert result["lift_m"] > 0.1 and result["lift_with_grip_s"] > 0.1
    assert result["target_error_m"] < 0.003
    assert result["other_shift_m"] < 0.001
    assert (np.abs(data["effort"]) <= model.effort + 1e-9).all()
    assert (np.abs(data["v"]) <= model.speed + 1e-9).all()
    assert (data["q"] <= model.limits[:, 1] + 1e-9).all()
    assert (data["q"] >= model.limits[:, 0] - 1e-9).all()
    assert (data["table_force_n"][-25:].sum(axis=0) > 0).all()
    assert data["time_s"].shape == (STEPS + 1,)
    for goal in GOALS:
        assert score(goal, bench.targets, data)["passed"] == (goal == "right-left")


@pytest.mark.parametrize(
    ("signal", "value", "expected"),
    [
        ("jaw_force_n", 0, "no_grasped_lift"),
        ("table_force_n", 0, "not_released"),
        ("velocity", 1, "not_settled"),
    ],
)
def test_release_and_grasp_checks_cannot_be_replaced_by_target_distance(
    bench, transfer, signal, value, expected
):
    _, data = transfer
    changed = {**data, signal: np.full_like(data[signal], value)}
    assert score("right-left", bench.targets, changed)["failure"] == expected


def test_incomplete_or_nonfinite_trace_is_not_a_normal_failure(bench, transfer):
    _, data = transfer
    for bad in (data["position"][:-1], np.full_like(data["position"], np.nan)):
        with pytest.raises(ValueError, match="complete finite"):
            score("right-left", bench.targets, {**data, "position": bad})


def test_scripted_weak_grip_and_hold_have_the_same_start(bench, transfer):
    _, normal = transfer
    weak, low = bench.execute("right-left", grip_n=0.05)
    still, hold = bench.execute("hold")
    assert weak["failure"] == "no_grasped_lift"
    assert still["passed"] and still["max_joint_change"] < 1e-5
    assert not score("right-left", bench.targets, hold)["passed"]
    for key in ("position", "rotation", "q", "v", "velocity", "angular_momentum"):
        np.testing.assert_array_equal(normal[key][0], low[key][0])
        np.testing.assert_array_equal(normal[key][0], hold[key][0])


def test_invalid_actuation_fails_before_execution(bench):
    for kw in (
        {"grip_n": 29},
        {"grip_n": np.nan},
        {"efforts": np.zeros((1, 6))},
        {"efforts": np.full((STEPS, 6), np.inf)},
        {"efforts": np.full((STEPS, 6), 100.0)},
    ):
        with pytest.raises(ValueError):
            bench.execute("left-right", **kw)
