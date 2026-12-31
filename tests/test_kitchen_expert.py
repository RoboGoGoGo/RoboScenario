"""Integration checks against contact physics, including deliberate actuator misses."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

import roboassets as ra

from roboscenario import tasks
from roboscenario.kitchen import expert, outcomes, trials
from roboscenario.kitchen.finishes import DARK
from roboscenario.kitchen.layout import NoWorktopError
from roboscenario.kitchen.station import build_station


def _tomato():
    return build_station(2300, **tasks.resolve("put_tomato_in_bowl", "tomato", 2300))


def test_plan_around_obstacle_or_reject_before_motion():
    st = _tomato()
    item = next(p for p in st.places if p.name == st.item)
    center = (item.root[:3, 3] + st.landing) / 2
    original = st.places

    def block(height):
        box = ra.Part("box", (0, 0, height / 2), (0.025, 0.025, height), DARK)
        st.places = (*original, ra.Place("obstacle", ra.Asset("obstacle", [box]), tuple(center)))

    block(0.167)
    data = trials.execute(st)
    assert outcomes.score(st, data)["passed"]
    attempt = data["expert"]["attempts"][0]
    assert attempt["extra_lift_m"] > 0.025
    assert attempt["grasp_shift_m"] == 0.0
    block(0.4)
    with pytest.raises(NoWorktopError, match="clear grasp"):
        trials.execute(st)
    assert st.world.state_dict() == st.initial


@pytest.mark.parametrize("recover", [True, False])
def test_missed_grasp_reopens_and_retries_without_reset(monkeypatch, recover):
    st = _tomato()
    step = st.world.step
    tick = 0

    def disable_close(action):
        nonlocal tick
        tick += 1
        if not recover or tick <= expert.pinch_ticks(st):
            action["arm.effort"][st.jaws] = 0
        return step(action)

    with monkeypatch.context() as fault:
        fault.setattr(st.world, "step", disable_close)
        data = trials.execute(st)
    result = outcomes.score(st, data)
    first, second = result["expert"]["attempts"]
    assert first["contact"] is False and second["contact"] is recover
    assert first["grasp_shift_m"] != second["grasp_shift_m"]
    assert result["passed"] == recover
    assert len(data["effort"]) == tick == len(data["q"]) - 1
    assert tick % 25 == 0
    if recover:
        assert result["events"]["lift"] > second["pinch_tick"]
        replay = trials.execute(st, efforts=data["effort"])
        np.testing.assert_array_equal(replay["position"], data["position"])
        np.testing.assert_array_equal(replay["q"], data["q"])
    else:
        assert result["expert"]["stop"] == "missed_twice"
        assert result["failure"] == "no_grasped_lift"
