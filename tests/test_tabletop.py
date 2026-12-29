"""Each tabletop goal requires real object motion and contact."""

import numpy as np
import pytest

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "seed,action",
    [
        (1600, "slide_board"),
        (1610, "turn_mug"),
        (1620, "center_pan"),
        (1630, "separate_cups"),
        (1640, "uncover_pot"),
        (1650, "cover_pot"),
        (1660, "nest_bowl"),
        (1670, "rack_plate"),
        (1680, "hang_ladle"),
        (1690, "upright_bottle"),
    ],
)
def test_tabletop_outcomes(seed, action):
    obj = tasks.shuffle(seed, action)["object"]
    st = build_station(seed, **tasks.resolve(action, obj, seed))
    data = trials.execute(st)
    outcome = outcomes.score(st, data)
    assert outcome["passed"], outcome
    assert outcome["goal_met"]
    assert st.steps % 25 == 0
    no_grip = dict(data, jaw_n=np.zeros_like(data["jaw_n"]))
    assert not outcomes.score(st, no_grip)["passed"]
    unchanged = {
        **data,
        **{k: np.broadcast_to(data[k][0], data[k].shape) for k in ("position", "rotation")},
    }
    assert not outcomes.score(st, unchanged)["passed"]
