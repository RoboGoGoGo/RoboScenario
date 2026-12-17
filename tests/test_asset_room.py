from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.asset_room import generate


def test_replay_and_layout_diversity():
    seen = set()
    for seed in range(100):
        room = generate(seed, count=8)
        seen.add(tuple(p.name for p in room.furniture) + (room.furniture[-1].center,))
        assert len(room.objects) == 8
        assert len(room.tasks) == 19
    assert len(seen) == 100
    assert generate(8) == generate(8)


def test_invalid_clearance_and_support():
    room = generate(1)
    a, b, *rest = room.furniture
    with pytest.raises(ValueError, match="clearance"):
        replace(room, furniture=(a, replace(b, center=a.center), *rest)).validate()
    item = room.objects[0]
    with pytest.raises(ValueError, match="support"):
        replace(room, objects=(replace(item, center=(0, 0, 1.5)),)).validate()
    with pytest.raises(ValueError, match="overlaps"):
        replace(room, objects=(item, replace(item, name="duplicate"))).validate()


def test_simulated_goal_and_reset():
    room = generate(42, count=1)
    w = room.world(iterations=12)
    task = next(t for t in room.tasks if t.component == "bank.drawer_1")
    assert not task.success(w)
    initial = w.observe()
    action = w.key(task.component, "effort")
    w.step({action: 25}, steps=80)
    assert task.success(w)
    assert not any(t.success(w) for t in room.tasks if t != task)
    payload = w.key("item_0.body", "position")
    np.testing.assert_allclose(w.observe()[payload], initial[payload], atol=2e-4)
    w.reset()
    assert not task.success(w)
    np.testing.assert_array_equal(w.observe()[payload], initial[payload])


@pytest.mark.parametrize("height", [0.45, 0.95, 1.2])
def test_placements_and_lift_thresholds_follow_the_table(height):
    room = generate(8, count=4, table_height=height)
    world = room.world()
    initial = world.observe()
    for obj in room.objects:
        assert obj.bounds[0, 2] == pytest.approx(height)
        goal = next(t for t in room.tasks if t.name == f"lift_{obj.name}")
        z = initial[world.key(goal.component, goal.field)][2]
        assert goal.goal == pytest.approx(z + 0.10)
        assert not goal.success(world)


def test_table_leaves_lift_clearance():
    with pytest.raises(ValueError, match="lift goal"):
        generate(8, table_height=2.75)
