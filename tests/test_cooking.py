"""The cooking score depends on the observed tip, not just the final pose."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.activities import COOKING
from roboscenario.kitchen.cookware import FILL
from roboscenario.kitchen.hob_motion import HobMotion, pattern
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("name", [a.name for a in COOKING if a.between])
@pytest.mark.parametrize("side", (-1, 1))
def test_tool_motion(name, side):
    op = HobMotion(name, np.zeros(3), np.eye(3), FILL[name][1], side)
    nodes = list(op.route())
    segments = []
    knots = pattern(name)
    for i, ((a, _), (b, n)) in enumerate(zip(nodes, nodes[1:])):
        t = (n or 75) if len(knots) < 20 or i == 0 or i >= len(knots) else 46
        segments.append(np.linspace(a, b, t, endpoint=False))
    tip = np.vstack(segments)
    held = np.ones(len(tip), dtype=bool)
    measured = op.measure(tip, held, 0)
    assert measured is not None
    first, end, raised = measured["ticks"]
    assert 0 < first < end < raised < len(tip)
    assert measured["movement_m"] > 0.12
    # A static dip, shallow approach, and interrupted sweep all fail.
    altered = tip.copy()
    altered[:, :2] = 0
    assert op.measure(altered, held, 0) is None
    assert op.measure(tip + [0, 0, 0.070], held, 0) is None
    held[(first + end) // 2] = False
    assert op.measure(tip, held, 0) is None


@pytest.mark.parametrize(
    "task,seed", [("stir_soup", 12801), ("start_egg_pot", 13524), ("stack_pancakes", 14100)]
)
def test_real_stove(task, seed):
    s = build_station(seed, **tasks.resolve(task, tasks.shuffle(seed, task)["object"], seed))
    oven = next(p for p in s.places if p.name == "oven")
    vessel = next(p for p in s.places if p.name == "cooking_vessel")
    cap = next(
        p
        for p in oven.asset.parts
        if p.name == ("cap_front_left" if seed % 2 else "cap_front_right")
    )
    xy = (np.array(vessel.center) - oven.center) @ oven.root[:3, :3]
    assert np.allclose(xy[:2], cap.center[:2])
    assert s.steps % 25 == 0
    assert s.torso_locked and s.support == "oven"
    if task == "stack_pancakes":
        assert s.goals[1][2] - s.goals[0][2] > 0.025
        assert np.allclose(s.goals[1][:2], s.goals[0][:2])
    if task == "stir_soup":
        assert s.item in s.processes
        assert s.goals[0][2] < vessel.bounds[1, 2]


def test_replay_rejects_misplaced_topping():
    from roboscenario.kitchen.counter_review import check_directions

    def placed(name, x, y, z):
        pose = np.eye(4)
        pose[:3, 3] = (x, y, z)
        return dict(name=name, pose=pose[:3].ravel())

    r = dict(
        task="stack_pancakes",
        instances=[
            placed("mobile_panda", 0, 0, 0),
            placed("cooking_vessel", 0, -0.5, 0.915),
            placed("first", 0, -0.55, 0.92),
            placed("second", 0, -0.45, 0.92),
        ],
        outcome=dict(workpieces=["first", "second"]),
    )
    check_directions(r, [[0.32, -0.5, 0.92], [0.32, -0.5, 0.95]])
    with pytest.raises(ValueError, match="topping"):
        check_directions(r, [[0.32, -0.5, 0.92], [0.39, -0.5, 0.95]])
    with pytest.raises(ValueError, match="topping"):
        check_directions(r, [[0.32, -0.5, 0.92], [0.32, -0.5, 0.92]])
