"""Guard against leakage, unsupported tasks and falsely successful animations."""

import json

import numpy as np
import pytest

from roboscenario.__main__ import main
from roboscenario.native import LiftValidator
from roboscenario.scenario import LiftProgram, Scenario, sample_behavior


@pytest.mark.parametrize(
    "change",
    [
        {"train_seeds": [1], "validation_seeds": [1]},
        {"train_seeds": [1, 1]},
        {"validation_seeds": []},
        {"train_seeds": [True]},
        {"max_steps": 401},
        {"max_steps": 0},
        {"camera_size": 1024},
        {"recipe": "arbitrary-robot"},
    ],
)
def test_reject_ambiguous_or_unbounded_jobs(change):
    value = json.loads(json.dumps(Scenario().to_dict()))
    with pytest.raises(ValueError):
        Scenario.from_dict({**value, **change})


def test_variation_is_seeded_and_controls_remain_in_native_bounds():
    assert sample_behavior(42) == sample_behavior(42)
    assert sample_behavior(42) != sample_behavior(43)
    for seed in range(10):
        program = LiftProgram([0, 0, 0.82], sample_behavior(seed))
        for _ in range(300):
            action, stage = program.act(np.array([0, 0, 0.82, 0, 0, 0, 0, 0]))
            assert np.isfinite(action).all() and np.max(np.abs(action)) <= 1
            assert stage in {"approach", "descend", "close", "lift", "hold"}


def test_validator_requires_contact_height_settling_and_continuous_hold():
    validator = LiftValidator(table_height=0.8, cube_half_height=0.02, hold_steps=3)
    state = {
        "position": [0, 0, 0.95],
        "velocity": [0, 0, 0],
        "grasped": True,
        "native_success": True,
    }
    # A floating/teleported block or premature native success cannot pass by height alone.
    for change in (
        {"grasped": False},
        {"native_success": False},
        {"position": [0, 0, 0.85]},
        {"velocity": [0, 0, 1]},
    ):
        assert not validator.observe(**{**state, **change})["success"]
    assert not validator.observe(**state)["success"]
    assert not validator.observe(**state)["success"]
    assert not validator.observe(**{**state, "grasped": False})["success"]
    assert not validator.observe(**state)["success"]
    assert not validator.observe(**state)["success"]
    assert validator.observe(**state)["success"]


def test_dry_run_has_no_execution_or_filesystem_side_effects(tmp_path, capsys):
    destination = tmp_path / "absent"
    assert main(["generate", "--output", str(destination), "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["executed"] and result["max_transitions"] == 660
    assert not destination.exists()


def test_export_rejects_incomplete_or_errored_jobs(tmp_path):
    from roboscenario.generate import export_policy_dataset

    pytest.importorskip("robopolicy")
    for value in ({"complete": False, "errors": 0}, {"complete": True, "errors": 1}):
        (tmp_path / "summary.json").write_text(json.dumps(value))
        with pytest.raises(ValueError, match="finished generation job"):
            export_policy_dataset(tmp_path)
    assert not (tmp_path / "dataset.json").exists()
