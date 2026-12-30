"""Muffin tins and dessert assortments have specific target arrangements."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario.kitchen.activities import BAKING
from roboscenario.kitchen.counter_review import _check_meal
from roboscenario.kitchen.service import piece


@pytest.mark.parametrize("task", BAKING, ids=lambda j: j.name)
def test_three_distinct_shapes_for_each_handled_item(task):
    for keys, _, _ in task.moves:
        shapes = set()
        for i, key in enumerate(keys):
            item, grip = piece(key, i)
            envelope = next(p for p in item.parts if p.collision)
            assert 0 < grip < envelope.size[-1]
            shapes.add(tuple(envelope.size))
        assert len(shapes) == 3


@pytest.mark.parametrize(
    "goal,offsets",
    [
        ("muffin_pan", [(0, -0.097), (0, 0), (0, 0.097)]),
        ("bonbon_box", [(0.056, -0.052), (-0.056, -0.052), (0.056, 0.052), (-0.056, 0.052)]),
        ("fruit_tart", [(0, -0.058), (0.051, 0.036), (-0.051, 0.036)]),
        ("muffin_rack", [(0.045, -0.044), (-0.045, 0.044)]),
    ],
)
def test_recipe_requires_the_right_compartment(goal, offsets):
    origin = np.array([1.7, 2.3, 0])
    fixtures = {"cooling_rack" if goal == "muffin_rack" else goal: origin}
    actual = np.asarray([[x, y, 0.009] for x, y in offsets]) + origin
    _check_meal(goal, actual, fixtures)
    actual[[0, 1]] = actual[[1, 0]]
    with pytest.raises(ValueError, match="assigned"):
        _check_meal(goal, actual, fixtures)
