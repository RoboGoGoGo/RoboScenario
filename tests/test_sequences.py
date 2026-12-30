"""Repeated grasps need measured, individual releases on the same physical object."""

from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.activities import ACTIVITIES
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.sequence_review import directions, visits
from roboscenario.kitchen.sequence_score import parked
from roboscenario.kitchen.sequences import expand
from roboscenario.kitchen.station import build_station


def test_handoff_plan_rejects_new_body_or_swap():
    job = ACTIVITIES["rack_then_box"]
    with pytest.raises(ValueError):
        replace(job, order=(0, 1, 1))
    with pytest.raises(ValueError):
        replace(job, order=(1, 0, 1))
    with pytest.raises(ValueError):
        replace(job, order=(0, 1))


@pytest.mark.parametrize(
    "name,seed",
    [
        ("weigh_then_pack", 17403),
        ("swap_breakfast_plates", 17805),
        ("reorder_bento", 17922),
        ("reorder_bento", 17906),
    ],
)
def test_sequence_uses_actual_prior_placement(name, seed):
    job = ACTIVITIES[name]
    scene = build_station(seed, **tasks.resolve(name, job.objects[seed % 3], seed))
    assert len(scene.items) == len(set(job.order))
    assert scene.torso_locked
    if name == "swap_breakfast_plates":
        # With the egg in front, face the working area from the roll
        # side to keep the next target visible during the two handoffs.
        view = next(s for s in scene.arm.base.asset.sensors if s.name == "onboard")
        assert view.eye_m[0] < 0
    positions = {p.name: p for p in scene.places}
    loads = [
        (positions[n], target, 0.03) for n, target in zip(scene.items, scene.goals, strict=True)
    ]
    legs = expand(scene.visits, loads)
    assert tuple(a.name for a, _, _ in legs) == tuple(scene.items[i] for i in job.order)
    np.testing.assert_allclose(legs[-1][0].center, legs[0][1])
    frame = scene.arm.base.root
    fixtures = {k: (p.root[:3, 3] - frame[:3, 3]) @ frame[:3, :3] for k, p in positions.items()}
    local = (np.array([t for _, t, _ in legs]) - frame[:3, 3]) @ frame[:3, :3]
    directions(job, local, fixtures)
    with pytest.raises(ValueError):
        directions(job, local[::-1], fixtures)


def test_held_load_and_sliding_load_are_not_parked():
    root = np.zeros((125, 3))
    free = np.ones(125, bool)
    still = free.copy()
    assert parked(root, free, still, root[0], 0, 125)
    assert not parked(root, free, still, root[0], 0, 74)
    free[1] = False
    assert not parked(root, free, still, root[0], 0, 125)
    free[1] = True
    root[78, 1] = 0.006
    assert not parked(root, free, still, root[0], 0, 125)


def weighing_replay():
    p = np.tile(np.eye(4)[:3], (910, 1, 1))
    p[110:205, 2, 3] = 0.105
    p[205:511, 0, 3] = 0.17
    p[511:630, 2, 3] = 0.14
    p[630:, 0, 3] = 0.35
    events = [
        dict(workpiece="lemon", grasp=101, release=205, support_n=0.981, mass_g=100),
        dict(workpiece="lemon", grasp=510, release=630, support_n=0.981),
    ]
    outcome = dict(
        passed=True,
        workpieces=["lemon", "lemon"],
        events=dict(transfers=events),
        step_ticks=[140, 400, 550, 795],
    )
    return dict(outcome=outcome, step_ticks=outcome["step_ticks"], motion={"lemon.body": p})


@pytest.mark.parametrize(
    "error", ["switched", "mass", "unstable", "no_second_lift", "early", "missing"]
)
def test_independent_replay_review(error):
    r = weighing_replay()
    job = ACTIVITIES["weigh_then_pack"]
    events = visits(job, r)
    if error == "switched":
        r["outcome"]["workpieces"][-1] = "replacement"
    elif error == "mass":
        events[0]["mass_g"] = 82
    elif error == "unstable":
        r["motion"]["lemon.body"][345, 1, 3] = 0.03
    elif error == "no_second_lift":
        r["motion"]["lemon.body"][550, 2, 3] = 0
    elif error == "early":
        events[-1]["grasp"] = 401
    else:
        events.pop()
    with pytest.raises(ValueError):
        visits(job, r)


def test_camera_covers_same_instance_during_second_carry():
    trial = weighing_replay()
    trial["frames"] = [
        dict(tick=t, sensors={"onboard": {"visible_pixels": {"lemon": 10}}})
        for t in (0, 150, 450, 550)
    ]
    assert covered(trial, "lemon", ("lemon",))
    assert not covered(trial, "lemon", ("lemon", "extra"))
    trial["frames"][-1]["sensors"]["onboard"]["visible_pixels"]["lemon"] = 0
    assert not covered(trial, "lemon", ("lemon",))
