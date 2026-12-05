"""Native planner checks are opt-in and run in the isolated planning profile."""

import os

import pytest

from roboscenario.scenario import MANISKILL_RECIPES, Scenario


def test_native_recipes_keep_robot_controller_and_camera_explicit():
    for recipe, (task, instruction) in MANISKILL_RECIPES.items():
        scenario = Scenario(recipe=recipe)
        config = scenario.task_config()
        assert config.backend == "maniskill" and config.task == task
        assert config.robots == ("panda",) and config.cameras == ("base_camera",)
        assert config.kwargs["control_mode"] == "pd_joint_pos"
        assert config.instruction == instruction
        with pytest.raises(ValueError, match="native scenes"):
            Scenario(recipe=recipe, world={})
        with pytest.raises(ValueError, match="Target selection"):
            Scenario(recipe=recipe, target="ycb_lemon")


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_MANISKILL_TESTS") != "1",
    reason="Requires the qualified ManiSkill planning profile",
)
@pytest.mark.parametrize("recipe", MANISKILL_RECIPES)
def test_native_teacher_episodes_keep_aligned_actions_and_held_out_splits(tmp_path, recipe):
    from robogogogo.workbench.datasets import inspect_dataset
    from robogogogo.workbench.episodes import Episode

    from roboscenario.generate import export_policy_dataset, generate

    output = tmp_path / "data"
    summary = generate(
        Scenario(
            recipe=recipe,
            max_steps=400,
            camera_size=64,
            train_seeds=(0,),
            validation_seeds=(100000,),
        ),
        output,
    )
    assert summary["errors"] == 0 and summary["successful"] == 2
    export_policy_dataset(output)  # Does not import RoboPolicy.
    result = inspect_dataset(output)
    assert (
        result["goalbc_ready"]
        and result["state_dimensions"] == 18
        and result["action_dimensions"] == 8
    )
    for row in summary["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.data["state"].shape[0] == episode.steps + 1
        assert all(name.startswith("agent.") for name in episode.spec.state_names)
        assert episode.manifest["policy"]["runtime"]["scene_parameters"]["upstream"][
            "source_sha256"
        ]
        assert set(episode.images(0)) == {"base_camera"}


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_MANISKILL_TESTS") != "1",
    reason="Requires the qualified ManiSkill planning profile",
)
def test_planner_budget_keeps_failed_native_transitions(tmp_path):
    from robogogogo.workbench.episodes import Episode

    from roboscenario.generate import export_policy_dataset, generate

    output = tmp_path / "bounded"
    result = generate(
        Scenario(
            recipe="maniskill-pick-cube-v1",
            max_steps=1,
            camera_size=64,
            train_seeds=(3,),
            validation_seeds=(100003,),
        ),
        output,
    )
    assert result["errors"] == 0 and result["successful"] == 0
    for row in result["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.steps == 1 and row["status"] == "truncated"
        assert episode.data["state"].shape == (2, 18)
        assert episode.summary()["success"] is False
    with pytest.raises(ValueError, match="successful episode"):
        export_policy_dataset(output)


def test_unqualified_host_fails_before_any_runtime_install(tmp_path, monkeypatch):
    from roboscenario.runtime import ensure_simulator

    monkeypatch.setattr("roboscenario.runtime.sys.platform", "darwin")
    with pytest.raises(ValueError, match="Linux x86_64"):
        ensure_simulator(
            tmp_path,
            checkout=None,
            provider="maniskill",
            run=lambda command: pytest.fail("Unsupported hosts must not install a runtime"),
        )
    assert not list(tmp_path.iterdir())
