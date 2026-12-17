import json
from pathlib import Path

import numpy as np
import pytest

from roboscenario.curriculum.benchmark import plan, report
from roboscenario.curriculum.replay import reference
from roboscenario.curriculum.scene import cavity, infer_motion
from roboscenario.curriculum.tasks import execute, feedback, generate, score

ROOT = Path(__file__).resolve().parents[1]
ROBOT = json.loads((ROOT / "examples/curriculum/robot.json").read_text())


def package(split="development", seed=3, level=2):
    objects = {
        "a": dict(
            label="puck",
            role="item",
            mass_kg=0.2,
            bounds=[[0, 0, 0], [0.08, 0.08, 0.07]],
            blocked=False,
            access_candidate="c",
        ),
        "b": dict(
            label="box",
            role="container",
            bounds=[[1, 1, 0], [1.5, 1.5, 0.5]],
            interior=[[1.1, 1.1, 0.1], [1.4, 1.4, 0.5]],
            blocked=False,
        ),
        "c": dict(
            label="panel",
            role="joint",
            joint="hinge",
            limits=[-90, 0],
            kind="hinge",
            bounds=[[0.1, 0, 0], [0.15, 0.5, 0.5]],
            blocked=False,
        ),
    }
    return generate(
        dict(room=split, split=split, layers=[split + "-file"], objects=objects), ROBOT, seed, level
    )


@pytest.mark.parametrize(
    "case,expected",
    [
        ("valid", "settled"),
        ("wrong", "wrong_item"),
        ("held", "still_held"),
        ("outside", "outside"),
        ("timeout", "timeout"),
        ("error", "simulation_error"),
        ("closed", "access_closed"),
    ],
)
def test_transfer(case, expected):
    task = package()["tasks"][0]
    result = score(task, reference(task, case))
    assert result["reason"] == expected
    assert result["status"] == (
        "success" if case == "valid" else "invalid" if case == "error" else "failure"
    )


def test_reject():
    scene = package()["scene"]
    for robot in [
        dict(ROBOT, reach_m=0.1),
        dict(ROBOT, opening_m=0.01),
        dict(ROBOT, payload_kg=0.01),
        dict(ROBOT, skills=["transfer"]),
    ]:
        assert generate(scene, robot, 1)["rejected"]
    scene["objects"]["c"]["blocked"] = True
    assert not generate(scene, ROBOT, 1)["tasks"]
    scene["objects"]["c"]["blocked"] = False
    scene["objects"]["b"]["interior"][1][0] = 1.12
    assert generate(scene, ROBOT, 1)["rejected"][0]["reason"] == "insufficient clearance"


def test_trace_validation():
    task = package()["tasks"][0]
    ep = reference(task, "valid")
    ep["frames"][-1]["support"] = {}
    assert score(task, ep)["reason"] == "unsettled"
    ep["frames"][0]["step"] = 1
    assert score(task, ep)["status"] == "invalid"
    with pytest.raises(ValueError):
        score(dict(task, budget=70), ep)


def test_feedback():
    pkg = package()
    task = pkg["tasks"][0]
    fail = reference(task, "outside")
    good = reference(task, "valid")
    with pytest.raises(ValueError, match="Diagnostics"):
        plan([pkg], feedback([pkg], [fail]), "ckpt", 100, [1, 2])
    for ep in (good, fail):
        ep["controller"] = "mock-policy"
    selection = feedback(
        [pkg], [fail, fail, good, dict(reference(task, "error"), controller="mock-policy")]
    )
    assert selection["duplicates"] == 1
    assert {x["task"]["level"] for x in selection["curriculum"]} == {1, 2, 3}
    assert len({x["task"]["reset"]["mass_kg"] for x in selection["curriculum"]}) == 3
    reserved = package("heldout", 99)
    assert not feedback([reserved], [reference(reserved["tasks"][0], "outside")])["curriculum"]
    runs = plan([pkg, package("train"), reserved], selection, "ckpt", 100, [1, 2])
    assert len(runs) == 4 and all(
        x["steps"] == 100 and x["evaluate"] == runs[0]["evaluate"] for x in runs
    )
    assert all(t["split"] != "heldout" for run in runs for t in run["sampling_pool"])
    with pytest.raises(ValueError, match="seed"):
        plan([pkg, package("train"), package("heldout")], selection, "ckpt", 100, [1, 2])
    reserved["scene"]["layers"] = pkg["scene"]["layers"]
    with pytest.raises(ValueError, match="overlap"):
        feedback([pkg, reserved], [])
    (row,) = report(
        [task],
        [
            dict(e, arm="baseline", seed=i)
            for i, e in enumerate(
                [good, fail, dict(reference(task, "error"), controller="mock-policy")]
            )
        ],
    )
    assert (
        row["valid"] == 2 and row["invalid"] == 1 and row["wilson95"][0] < 0.5 < row["wilson95"][1]
    )


@pytest.mark.parametrize("level,expected_levels", [(0, {0, 1}), (2, {1, 2, 3}), (4, {3, 4})])
def test_failed_condition_remains_in_training_schedule(level, expected_levels):
    pkg = package(level=level)
    task = pkg["tasks"][0]
    failure = dict(reference(task, "outside"), controller="mock-policy")
    selection = feedback([pkg], [failure])
    cases = {entry["task"]["id"]: entry for entry in selection["curriculum"]}
    assert cases[task["id"]] == dict(task=task, purpose="outside")
    assert {entry["task"]["level"] for entry in cases.values()} == expected_levels

    schedules = plan(
        [pkg, package("train"), package("heldout", 99)], selection, "ckpt", 100, [1, 2]
    )
    for schedule in schedules:
        if schedule["arm"] == "feedback":
            assert task in schedule["sampling_pool"]
        assert task["id"] not in schedule["evaluate"]


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_outcomes_keep_failed_condition_without_duplicates(reverse):
    pkg = package()
    task = pkg["tasks"][0]
    episodes = [
        dict(reference(task, case), controller="mock-policy") for case in ("outside", "valid")
    ]
    if reverse:
        episodes.reverse()
    selection = feedback([pkg], episodes)
    retries = [entry for entry in selection["curriculum"] if entry["task"]["id"] == task["id"]]
    assert retries == [dict(task=task, purpose="outside")]


def test_invalid_condition_does_not_become_practice():
    pkg = package()
    episode = dict(reference(pkg["tasks"][0], "error"), controller="mock-policy")
    assert not feedback([pkg], [episode])["curriculum"]


def test_joint_and_privilege():
    task = package()["tasks"][1]

    class Env:
        def reset(self, t):
            self.q = 0

        def observe(self):
            return dict(rgb={}, proprioception=[], secret=42)

        def measure(self):
            return dict(joint="hinge", position=self.q)

        def step(self, action):
            self.q = action

    seen = []

    def policy(instruction, obs):
        seen.append(obs)
        if len(seen) <= 5:
            return task["reset"]["target"]

    ep = execute(task, Env(), policy)
    assert score(task, ep)["status"] == "success"
    assert set(seen[0]) == {"rgb", "proprioception"}
    ep["frames"][-1]["position"] = 0
    assert score(task, ep)["reason"] == "target_missed"


def test_geometry():
    shapes = np.array(
        [
            [[0, 0, 0], [1, 1, 0.03]],
            [[0, 0, 0], [0.02, 1, 0.4]],
            [[0.98, 0, 0], [1, 1, 0.4]],
            [[0, 0, 0], [1, 0.02, 0.4]],
            [[0, 0.98, 0], [1, 1, 0.4]],
        ]
    )
    assert cavity(shapes)[0][2] == 0.03
    assert cavity(shapes[:-1]) is None
    a = np.linspace(0, np.pi / 2, 10)
    hinge = infer_motion(np.stack([np.cos(a), np.sin(a), a * 0], axis=1))
    assert hinge["travel_deg"] == pytest.approx(90)
    assert infer_motion(np.stack([a, a * 0, a * 0], axis=1))["kind"] == "slide"
    with pytest.raises(ValueError):
        infer_motion(np.zeros((6, 3)))


@pytest.mark.parametrize(
    "room,item",
    [("living-room", "toy-car"), ("bedroom", "desk-book"), ("laundry", "practice_block")],
)
@pytest.mark.parametrize("suffix", ["", "-robot"])
def test_usd(room, item, suffix):
    import os
    import subprocess
    import sys

    usd = Path(os.environ.get("USD_PYTHON", ROOT / "runs/usd-build/bin/python"))
    if not usd.exists():
        pytest.importorskip("pxr.Usd")
        usd = Path(sys.executable)
    stages = Path(os.environ.get("USD_STAGES", ROOT / "runs/usd")).resolve()
    if not (stages / (room + suffix) / "room.usdc").exists():
        pytest.skip("Build local stages first")
    subprocess.run(
        [
            str(usd),
            "tests/check_curriculum_usd.py",
            room,
            item,
            suffix,
        ],
        cwd=ROOT,
        env=dict(os.environ, PYTHONPATH="src", USD_STAGES=str(stages)),
        check=True,
    )


def test_draft(tmp_path):
    import os
    import subprocess
    import sys

    usd = Path(os.environ.get("USD_PYTHON", ROOT / "runs/usd-build/bin/python"))
    if not usd.exists():
        pytest.importorskip("pxr.Usd")
        usd = Path(sys.executable)
    spec = tmp_path / "panel.json"
    output = tmp_path / "scene.usda"
    data = json.loads((ROOT / "examples/curriculum/panel.json").read_text())

    def draft():
        spec.write_text(json.dumps(data))
        return subprocess.run(
            [str(usd), "-m", "roboscenario.curriculum", "draft", str(spec), "-o", str(output)],
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH="src"),
            capture_output=True,
        )

    data["obstacles_m"] = [[[0.28, 0.3, 0.6], [0.4, 0.4, 0.7]]]
    assert b"obstruction" in draft().stderr and not output.exists()
    data["obstacles_m"] = []
    assert draft().returncode == 0 and "PhysicsRevoluteJoint" in output.read_text()
    output = tmp_path / "slide.usda"
    data["track_m"] = [[0.5, i * 0.1, 0.7] for i in range(5)]
    assert draft().returncode == 0 and "PhysicsPrismaticJoint" in output.read_text()


def test_report_requires_matched_cases_between_arms():
    task = package()["tasks"][0]
    trial = dict(reference(task, "valid"), controller="mock-policy", arm="uniform", seed=8)
    with pytest.raises(ValueError, match="identical tasks and seeds"):
        report([task], [trial, dict(trial, arm="feedback", seed=9)])
    rows = report([task], [trial, dict(trial, arm="feedback", error="runtime stopped")])
    assert sum(row["invalid"] for row in rows) == 1
