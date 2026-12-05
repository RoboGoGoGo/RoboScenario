"""Opt-in physical acceptance of composed programs and independent Core replay."""

import os

import pytest

from roboscenario.composition import Program, program_presets
from roboscenario.generate import export_policy_dataset, generate
from roboscenario.scenario import Scenario

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_COMPOSER_TESTS") != "1",
    reason="Requires explicitly enabled native MuJoCo/robosuite physics",
)


@pytest.mark.parametrize("name", ["sort-and-push", "two-object-sort", "shared-tray", "push-two"])
def test_programs_preserve_physical_order_and_replay_in_core(tmp_path, name):
    from robogogogo.workbench.backends import make_environment
    from robogogogo.workbench.datasets import inspect_dataset
    from robogogogo.workbench.episodes import Episode
    from robogogogo_sdk.datasets import canonical_contract, contract_hash

    program = Program(program_presets()[name]["program"])
    output = tmp_path / name
    result = generate(
        Scenario(
            recipe="workcell-program-v1",
            program=program.to_dict(),
            camera_size=64,
            max_steps=1600,
            train_seeds=(4,),
            validation_seeds=(100004,),
        ),
        output,
    )
    assert result["errors"] == 0 and result["successful"] == 2
    export_policy_dataset(output)
    assert inspect_dataset(output)["verified"]
    episode = Episode(output / result["episodes"][0]["episode"])
    assert episode.data["state"].shape == (episode.steps + 1, 8)
    assert episode.data["action"].shape == (episode.steps, 7)
    assert episode.spec.task_metadata["privileged_state"] is False
    check = episode.diagnostics[-1]["scenario"]
    assert check["program_step"] == len(program.value["steps"])
    assert check["retained_final_conditions"]
    assert [event["step"] for event in check["events"] if event["status"] == "passed"] == list(
        range(len(program.value["steps"]))
    )
    native = make_environment(episode.spec.config)
    try:
        native.reset(episode.manifest["seed"])
        assert contract_hash(canonical_contract(native.spec.to_dict())) == contract_hash(
            canonical_contract(episode.spec.to_dict())
        )
        for action in episode.data["action"]:
            replay = native.step(action)
            if replay.terminated or replay.truncated:
                break
        assert replay.success is True
    finally:
        native.close()


def test_bounded_program_failure_keeps_both_split_recordings(tmp_path):
    from robogogogo.workbench.episodes import Episode

    output = tmp_path / "short"
    result = generate(
        Scenario(
            recipe="workcell-program-v1",
            max_steps=1,
            camera_size=64,
            train_seeds=(0,),
            validation_seeds=(100000,),
        ),
        output,
        report=True,
    )
    assert result["errors"] == 0 and result["successful"] == 0
    assert (output / "report.html").is_file()
    for row in result["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.steps == 1 and episode.summary()["success"] is False
    with pytest.raises(ValueError, match="successful episode"):
        export_policy_dataset(output)


@pytest.mark.parametrize(
    "source, destination",
    [
        ([-0.1, -0.12], [0.13, -0.12]),
        ([0.04, 0], [-0.18, 0]),
        ([-0.1, -0.12], [-0.1, 0.14]),
        ([-0.1, 0.12], [-0.1, -0.14]),
        ([-0.14, -0.14], [0.12, 0.12]),
        ([-0.14, 0.14], [0.12, -0.12]),
    ],
)
def test_pushes_in_both_axes_and_diagonals(source, destination):
    from roboscenario.bindings import make_binding, make_program
    from roboscenario.composition import default_program
    from roboscenario.scenario import sample_behavior

    value = default_program()
    value["objects"] = [dict(id="block", kind="block", color="red", position=source)]
    value["goals"] = [dict(id="zone", kind="region", color="blue", position=destination)]
    value["steps"] = [dict(skill="push", object="block", goal="zone")]
    binding = make_binding(
        Scenario(recipe="workcell-program-v1", program=value, camera_size=64, max_steps=1000)
    )
    try:
        observation = binding.reset(3)
        teacher = make_program(binding, sample_behavior(3))
        for _ in range(1000):
            action, _ = teacher.act(observation.state)
            if not teacher.current.closed_push:
                assert action[-1] < 0
            result = binding.step(action)
            observation = result.observation
            if result.terminated or result.truncated:
                break
        assert result.success is True, result.diagnostics
        assert result.diagnostics["scenario"]["peak_height_m"] < 0.05
        assert result.diagnostics["scenario"]["ever_contact"]
        assert result.diagnostics["scenario"]["resting"]
        assert result.diagnostics["scenario"]["retained_final_conditions"]
    finally:
        binding.close()
