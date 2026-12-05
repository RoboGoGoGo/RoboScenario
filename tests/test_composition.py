"""Programs are declarative, bounded, geometrically plausible and physically checked."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.composition import Program, default_program, program_presets
from roboscenario.composition_monitor import ProgramMonitor
from roboscenario.scenario import Scenario


def test_presets_roundtrip_and_variation_are_reproducible_without_mutating_input():
    for row in program_presets().values():
        source = copy.deepcopy(row["program"])
        program = Program(source)
        assert Program(program.to_dict()).to_dict() == program.to_dict()
        assert program.sample(9) == program.sample(9)
        assert program.sample(9) != program.sample(10)
        assert source == row["program"]
        config = Scenario(
            recipe="workcell-program-v1", program=source, max_steps=1600
        ).task_config()
        assert config.robots == ("Panda",) and config.kwargs["state_mode"] == "eef"
        assert config.task == "WorkcellProgram" and config.max_steps == 1600
    with pytest.raises(ValueError):
        Scenario(recipe="workcell-pick-place-v1", program=default_program())
    with pytest.raises(ValueError):
        Scenario(recipe="workcell-program-v1", max_steps=2401)


@pytest.mark.parametrize(
    "fault",
    [
        "unknown-object",
        "unknown-goal",
        "place-first",
        "double-pick",
        "push-tray",
        "push-scan",
        "overlap",
        "too-many-steps",
        "bad-range",
        "duplicate-identity",
        "unbounded-attempts",
    ],
)
def test_invalid_programs_are_rejected_before_native_execution(fault):
    value = default_program()
    if fault == "unknown-object":
        value["steps"][0]["object"] = "not_present"
    elif fault == "unknown-goal":
        value["steps"][1]["goal"] = "not_present"
    elif fault == "place-first":
        value["steps"] = value["steps"][1:]
    elif fault == "double-pick":
        value["steps"][1] = dict(skill="pick", object="green_block")
    elif fault == "push-tray":
        value["steps"][2]["goal"] = "blue_tray"
    elif fault == "push-scan":
        value["objects"][1]["kind"] = "ycb_lemon"
    elif fault == "overlap":
        value["objects"][1]["position"] = value["objects"][0]["position"]
    elif fault == "too-many-steps":
        value["steps"] = [dict(skill="reach", object="red_block")] * 9
    elif fault == "bad-range":
        value["variation"]["position"] = 0.5
    elif fault == "duplicate-identity":
        value["objects"][1]["color"] = "red"
    elif fault == "unbounded-attempts":
        value["steps"][0]["attempts"] = 100
    with pytest.raises(ValueError):
        Program(value)


def test_push_corridor_and_shared_tray_capacity_are_validated():
    blocked = default_program()
    blocked["objects"].append(
        dict(id="obstacle", kind="block", color="blue", position=[0.005, 0.14])
    )
    with pytest.raises(ValueError, match="Push path intersects"):
        Program(blocked)
    shared = Program(program_presets()["shared-tray"]["program"])
    left, right = shared.destinations.values()
    assert np.linalg.norm(np.array(left) - right) > 0.05
    for slot in shared.destinations.values():
        assert np.max(np.abs(np.array(slot) - [0.14, 0]) + 0.025) < 0.071
    crowded = shared.to_dict()
    crowded["objects"].append(dict(id="brick", kind="brick", color="yellow", position=[-0.18, 0]))
    crowded["steps"] += [
        dict(skill="pick", object="brick"),
        dict(skill="place", object="brick", goal="blue_tray"),
    ]
    with pytest.raises(ValueError, match="cannot fit"):
        Program(crowded)


def monitor_fixture(*, steps=None):
    value = default_program()
    if steps is not None:
        value["steps"] = steps
    program = Program(value)
    adapter = SimpleNamespace(
        sampled=program.sample(0), config=SimpleNamespace(max_steps=2000), steps=0, ended=False
    )
    monitor = ProgramMonitor(program, adapter)
    scene = dict(
        eef=np.array([0.0, 0.0, 1.10]),
        objects={
            row["id"]: dict(
                position=np.array([*row["position"], 0.825]),
                speed=0.0,
                rotation=np.eye(3),
                grasp=False,
                contact=False,
            )
            for row in adapter.sampled["objects"]
        },
    )
    return monitor, adapter, scene


def observe(monitor, adapter, scene, *, ticks=1, grip=-1):
    from robogogogo.workbench.contracts import Observation, StepResult

    for _ in range(ticks):
        adapter.steps += 1
        result = monitor.observe(
            StepResult(
                Observation(np.zeros(8, dtype=np.float32), {}, adapter.steps / 20),
                0.0,
                False,
                False,
                False,
            ),
            np.r_[np.zeros(6), grip],
            scene,
        )
    return result


def test_goal_position_alone_and_completed_program_hints_never_label_success():
    monitor, adapter, scene = monitor_fixture()
    scene["objects"]["red_block"]["position"] = np.array([0.14, -0.14, 0.835])
    result = observe(monitor, adapter, scene, ticks=8)
    assert not result.success and monitor.index == 0
    scene["objects"]["red_block"]["position"][2] = 1.02
    result = observe(monitor, adapter, scene, ticks=8, grip=1)
    assert not result.success and monitor.index == 0  # Lift without native grasp is insufficient.


def test_ordered_predicates_require_contact_lift_commanded_release_and_retained_goals():
    steps = [
        dict(skill="pick", object="red_block"),
        dict(skill="place", object="red_block", goal="blue_tray"),
        dict(skill="reach", object="green_block"),
    ]
    monitor, adapter, scene = monitor_fixture(steps=steps)
    obj = scene["objects"]["red_block"]
    obj.update(position=np.array([-0.1, -0.14, 1.02]), grasp=True, contact=True)
    observe(monitor, adapter, scene, ticks=5, grip=1)
    assert monitor.index == 1
    obj.update(
        position=np.array([0.14, -0.14, 0.835]),
        grasp=False,
        contact=False,
        supports={"blue_tray": True},
    )
    scene["eef"] = np.array([0.14, -0.14, 1.10])
    observe(monitor, adapter, scene, ticks=8, grip=1)
    assert monitor.index == 1  # Closing while dropping is not commanded placement.
    observe(monitor, adapter, scene, ticks=5)
    assert monitor.index == 2
    obj["position"] = np.array([-0.14, -0.14, 0.825])  # Earlier destination is no longer satisfied.
    scene["eef"] = scene["objects"]["green_block"]["position"] + [0, 0, 0.14]
    result = observe(monitor, adapter, scene, ticks=5)
    assert monitor.index == 3 and not result.success
    assert result.diagnostics["scenario"]["retained_final_conditions"] is False


def test_retries_are_bounded_and_failed_attempts_are_retained():
    monitor, adapter, scene = monitor_fixture(
        steps=[dict(skill="pick", object="red_block", timeout=30, attempts=2)]
    )
    result = observe(monitor, adapter, scene, ticks=60)
    assert not result.success and result.terminated
    assert monitor.failed == "skill_attempts_exhausted"
    assert [row["attempt"] for row in monitor.events] == [1, 2]
    assert all(row["status"] == "failed" for row in monitor.events)


def test_saved_program_cli_and_scenario_config_are_equivalent(tmp_path, capsys):
    import json

    from roboscenario.__main__ import generation_scenario, main

    path = tmp_path / "program.json"
    path.write_text(json.dumps(default_program()))
    scenario = generation_scenario(program=path)
    assert scenario.recipe == "workcell-program-v1" and scenario.max_steps == 1600
    config = tmp_path / "job.json"
    config.write_text(json.dumps(scenario.to_dict()))
    assert generation_scenario(config=config).task_config() == scenario.task_config()
    with pytest.raises(ValueError, match="either"):
        generation_scenario(config=config, program=path)
    assert (
        main(
            [
                "generate",
                "--program",
                str(path),
                "--output",
                str(tmp_path / "not-created"),
                "--dry-run",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["max_transitions"] == 4800 and not (tmp_path / "not-created").exists()


def test_interrupted_report_never_appears_as_a_ready_artifact(tmp_path, monkeypatch):
    from roboscenario.generate import create_generation_report

    def interrupted(directory, output, **kwargs):
        output.write_text("<html>partial")
        raise KeyboardInterrupt()

    monkeypatch.setattr("robogogogo.workbench.report.create_report", interrupted)
    with pytest.raises(KeyboardInterrupt):
        create_generation_report(tmp_path)
    assert not list(tmp_path.iterdir())


def test_outdated_server_is_not_silently_reused(tmp_path, monkeypatch, capsys):
    import socket

    from roboscenario.web import serve

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    try:
        monkeypatch.setattr(
            "roboscenario.web.running_app",
            lambda _: dict(workspace=str(tmp_path), product="roboscenario"),
        )
        assert serve(port=port, workspace=tmp_path, no_browser=True) == 2
        assert "Ctrl+C" in capsys.readouterr().err
    finally:
        listener.close()


def test_surface_contact_is_required_even_when_pose_matches_expected_height():
    steps = [
        dict(skill="pick", object="red_block"),
        dict(skill="place", object="red_block", goal="blue_tray"),
    ]
    monitor, adapter, scene = monitor_fixture(steps=steps)
    obj = scene["objects"]["red_block"]
    obj.update(position=np.array([-0.1, -0.14, 1.02]), grasp=True, contact=True)
    observe(monitor, adapter, scene, ticks=5, grip=1)
    obj.update(
        position=np.array([0.14, -0.14, 0.835]),
        grasp=False,
        contact=False,
        supports={"blue_tray": False},
    )
    scene["eef"] = np.array([0.14, -0.14, 1.10])
    assert not observe(monitor, adapter, scene, ticks=8).success
    assert monitor.index == 1
    obj["supports"]["blue_tray"] = True
    assert observe(monitor, adapter, scene, ticks=5).success


def test_task_end_conditions_do_not_trust_program_progress():
    from robogogogo.workbench.contracts import Observation, StepResult

    from roboscenario.composition_monitor import observe_task_outcomes

    monitor, adapter, scene = monitor_fixture()
    adapter.monitor = monitor
    adapter.task_streak = 0
    adapter.config.kwargs = {
        "task_outcomes": [dict(skill="place", object="red_block", goal="blue_tray")]
    }
    body = scene["objects"]["red_block"]
    body["position"] = np.array([0.14, -0.14, 0.835])
    body["supports"] = {"blue_tray": True}
    monitor.grasped["red_block"] = True
    monitor.peak["red_block"] = 0.2
    result = StepResult(Observation(np.zeros(8), {}, 0), 0, False, False, False)
    for _ in range(5):
        outcome = observe_task_outcomes(adapter, result, np.r_[np.zeros(6), -1], scene)
    assert outcome.success and outcome.terminated and monitor.index == 0
    body["position"][0] = -0.2
    assert not observe_task_outcomes(adapter, result, np.r_[np.zeros(6), -1], scene).success
