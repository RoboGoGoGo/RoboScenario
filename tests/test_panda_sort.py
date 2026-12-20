"""Order, contact and held-out instructions affect the score and the learner independently."""

import numpy as np
import pytest

from roboscenario import PandaScene, audit_paths, generate_paths, load_path, panda_rollout, vla
from roboscenario import panda_sort as sort
from roboscenario.vla_review import _visibility

pytest.importorskip("numba")

FORWARD = "red-blue-then-green-orange"


def test_order_requires_two_complete_distinct_grasps():
    scene = PandaScene(seed=41000, task="sort", goal=FORWARD, size=48)
    commands = scene.sample_path(0)
    assert commands.shape == (200, 4)
    scene.follow(commands[:92])
    assert not scene.score()["success"]
    scene.follow(commands[92:])
    result = scene.score()
    assert result["success"] and result["first"]["settled"] and result["second"]["settled"]
    trace = scene.trace()
    for goal in (sort.RESERVED, "red-orange-then-green-blue", "red-blue"):
        scene.reset(goal=goal)
        assert not scene._score(trace)["success"]
    scene.reset(goal=FORWARD)
    trace["body_position"][-1, 0, 0] += 0.03
    assert not scene._score(trace)["success"]


def test_hold_return_and_lift_are_distinct():
    scene = PandaScene(seed=41000, task="sort", goal="green-return", size=48)
    scene.hold(steps=10)
    assert not scene.score()["success"]
    scene.reset()
    scene.follow(scene.sample_path(0))
    assert scene.score()["success"]
    returned = scene.trace()
    scene.reset(goal="green-lift")
    assert not scene._score(returned)["success"]
    scene.follow(scene.sample_path(0))
    assert scene.score()["held"] and scene.score()["success"]
    trace = scene.trace()
    trace["body_forces"][-1, 1, 0] = 0
    assert not scene._score(trace)["success"]
    scene.reset()
    scene.follow(scene.sample_path(0, grip=0.5))
    assert not scene.score()["success"]


def test_sort_training_and_review(tmp_path):
    path = tmp_path / "sort"
    result = generate_paths(
        path,
        seed=41000,
        task="sort",
        paths=1,
        goals=[FORWARD, sort.RESERVED, "green-lift"],
        reserved_goal=sort.RESERVED,
        size=48,
    )
    assert result["success"] == 3 and result["training_steps"] == 292
    assert audit_paths(path) == result
    contrast = sort.contrasts(path)
    assert contrast["alternative_checks"] == 36
    assert contrast["reversed_orders"] == 2 and not contrast["ambiguous"]
    assert len(vla.TrainingSet(path)) == 2
    assert vla.coverage(path)["training_sort_steps"] == 292
    doc = vla.manifest(path)
    key = f"layout-41000-{FORWARD}-p0"
    row = doc["episodes"][key]
    assert len({(r["start"], r["view_start"]) for r in doc["episodes"].values()}) == 1
    cut = row["measurements"]["handoff_tick"]
    ids = np.zeros((201, 2, 48, 48), np.uint16)
    ids[:cut, 0, :4] = 10
    ids[cut:, 1, :4] = 11
    ids[..., 4:8, :] = vla._finger_labels()[0]
    ids[..., 8:12, :] = vla._finger_labels()[1]
    visible = _visibility(doc, key, ids)
    assert visible["object"] == "package"
    assert visible["seen"] == [[True, False]] * cut + [[False, True]] * (200 - cut)
    held, remaining = load_path(path, f"layout-41000-{sort.RESERVED}-p0", frame=100)
    assert remaining.shape == (100, 4)
    with pytest.raises(ValueError, match="held-out"):
        held.save(tmp_path / "leak", split="train")
    other = tmp_path / "transfer"
    generate_paths(
        other, seed=41001, goals=["green-orange"], paths=1, reserved_goal="green-orange", size=48
    )
    with pytest.raises(ValueError, match="Conflicting reserved"):
        vla.TrainingSet([path, other])


def test_policy_replay_includes_second_transfer(tmp_path):
    path = tmp_path / "test"
    run = tmp_path / "policy"
    generate_paths(
        path, seed=41000, task="sort", goals=[FORWARD], paths=1, train=0, test=1, size=48
    )
    _, actions = load_path(path, f"layout-41000-{FORWARD}-p0")

    def factory():
        chunks = iter(np.split(actions, [80, 160]))
        return lambda obs: next(chunks)

    result = panda_rollout.evaluate(path, run, factory=factory, name="Replay", replan_every=80)
    assert result["success"] == 1
    assert panda_rollout.replay(path, run) == result
    doc, digest = vla._manifest(path)
    key, row = next(iter(doc["episodes"].items()))
    assert panda_rollout._trace(run, key, doc, digest)["action"].shape == (200, 4)
