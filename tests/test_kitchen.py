"""Countertop kinematics, physical outcomes, replay and negative controls."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.__main__ import main
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import COLORS, TASKS, Station, ik
from roboscenario.kitchen.trials import collect, execute, replay


def test_commands_share_a_physical_start_and_ik_reaches_both_cartons():
    a = Station(17, "pack", "green")
    for task in ("pack", "lift", "hold", "open", "store", "return"):
        assert a.initial == Station(17, task, "red").initial
    assert Station(18, "pack").initial != a.initial
    for name in COLORS:
        x, y, z = a.start[name]
        q = ik(x, y, z + 0.028)
        points = a.arm.points(dict(zip(a.model.joint_names, q, strict=True)))
        np.testing.assert_allclose(
            (points["left_contact"] + points["right_contact"]) / 2,
            [x, y, a.height + z + 0.028],
            atol=1e-9,
        )
    with pytest.raises(ValueError):
        ik(10, 10, 0)
    for invalid in (-1, True, 2**32):
        with pytest.raises(ValueError):
            Station(invalid, "pack")
    for bad in (np.full((a.steps, 8), np.nan), np.ones((5, 8)), np.full((a.steps, 8), 1e5)):
        with pytest.raises(ValueError):
            execute(a, efforts=bad)


@pytest.mark.parametrize("task", TASKS)
def test_native_outcome_and_contact_evidence(task):
    station = Station(0, task)
    trace = execute(station)
    assert score(station, trace)["passed"]
    assert (np.abs(trace["effort"]) <= station.model.effort).all()
    if task in ("open", "close", "cabinet", "press", "store"):
        assert not score(station, dict(trace, contact_n=np.zeros_like(trace["contact_n"])))[
            "passed"
        ]
    if "{item}" in TASKS[task]:
        assert not score(station, dict(trace, jaw_n=np.zeros_like(trace["jaw_n"])))["passed"]
    if task == "store":
        no_open = dict(trace, fixture=np.zeros_like(trace["fixture"]))
        assert not score(station, no_open)["passed"]
        lost = trace["position"].copy()
        lost[-10, 0, 0] += 0.10
        assert score(station, dict(trace, position=lost))["failure"] == "lost_during_closure"
    if task == "pack":
        assert not score(Station(0, "pack", "green"), trace)["passed"]
        assert not score(station, dict(trace, support_n=np.zeros_like(trace["support_n"])))[
            "passed"
        ]
    if task == "return":
        returned = trace["position"].copy()
        returned[:, :, 0] = returned[0, :, 0]
        assert not score(station, dict(trace, position=returned))["passed"]


def test_controls_and_replay(tmp_path):
    path = tmp_path / "source"
    assert main(["kitchen", "collect", str(path), "--task", "lift", "--control", "weak"]) == 0
    station, row, trace = replay(path)
    assert row["outcome"]["failure"] == "no_grasped_lift"
    with pytest.raises(FileExistsError):
        collect(path, task="lift", seed=0)
    assert not score(station, execute(station, stationary=True))["passed"]
    assert not score(station, execute(station, efforts=trace["effort"]))["passed"]
    doc = path / "manifest.json"
    row["initial"]["state"]["arm.q"][0] += 0.1
    doc.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="initial"):
        replay(path)


def test_batch_groups_controls_and_unseen_combinations(tmp_path):
    from roboscenario.kitchen.batch import _check_groups, name, plan, run
    from roboscenario.kitchen.dataset import eligible

    spec = plan(610, 2, 1, 1)
    rows = spec["attempts"]
    assert len({name(r) for r in rows}) == len(rows)
    assert {r["task"] for r in rows if r["reserved"]} == {"stow", "store"}
    for row in rows:
        if row["item"] == "green" and row["task"] in ("stow", "store"):
            assert row["split"] == "test"
    for key in ("start", "group"):
        with pytest.raises(ValueError, match="across splits"):
            _check_groups([{"split": split, key: "same"} for split in ("train", "test")])
    with pytest.raises(ValueError):
        plan(2**32 - 1, 1, 1, 1)
    (tmp_path / "plan.json").write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="changed"):
        run(tmp_path, plan(610, 1, 1, 1), 1)
    index = dict(errors=0, attempts=[dict(row, outcome={"passed": True}) for row in rows])
    path = tmp_path / "index.json"
    index["attempts"][0]["outcome"]["passed"] = False
    path.write_text(json.dumps(index))
    assert list(eligible(tmp_path)) == [
        r for r in index["attempts"][1:] if r["controller"] == "teacher"
    ]
    index["attempts"][-1]["split"] = "train"
    path.write_text(json.dumps(index))
    with pytest.raises(ValueError, match="disagrees"):
        list(eligible(tmp_path))


def test_learner_chunk_alignment_and_tamper_detection(tmp_path):
    from roboscenario.kitchen.dataset import episode
    from roboscenario.kitchen.trials import FORMAT
    from roboscenario.room_rgbd_capture import sha256

    raw = tmp_path / "source"
    sensors = tmp_path / "sensors"
    raw.mkdir()
    (sensors / "observations").mkdir(parents=True)
    action = np.arange(200).reshape(25, 8)
    q = np.zeros((26, 8))
    np.savez(raw / "trace.npz", effort=action, q=q, v=q, time_s=np.arange(26) / 250)
    row = dict(
        seed=5,
        task="pack",
        controller="teacher",
        item="red",
        outcome={"passed": True},
        group="example",
        pairs=1,
        sha256=sha256(raw / "trace.npz"),
    )
    doc = dict(
        row,
        format=FORMAT,
        steps=25,
        joints=list(range(8)),
        instruction=TASKS["pack"].format(item="red"),
    )
    (raw / "manifest.json").write_text(json.dumps(doc))
    frames = []
    for tick in (0, 25):
        file = sensors / "observations" / f"{tick}.npz"
        rgb = np.full((160, 224, 3), tick, dtype=np.uint8)
        np.savez(
            file, q=q[tick], v=q[tick], previous_action=action[:tick], front_rgb=rgb, wrist_rgb=rgb
        )
        frames.append(
            dict(tick=tick, time_s=tick / 250, observation_sha256=sha256(file), file=file.name)
        )
    trial = dict(doc, frames=frames, start_group="example", control_hz=250, action="joint_effort")
    meta = dict(trials=[trial], source_sha256=sha256(raw / "manifest.json"))
    (sensors / "manifest.json").write_text(json.dumps(meta))
    data = episode(tmp_path, row)
    np.testing.assert_array_equal(data["action"][0], action)
    assert data["front_rgb"][:, 0, 0, 0].tolist() == [0, 25]
    assert set(data) == {"front_rgb", "wrist_rgb", "q", "v", "instruction", "time_s", "action"}
    file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed kitchen frame"):
        episode(tmp_path, row)
