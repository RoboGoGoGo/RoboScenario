"""A free lid must leave the opening while the pot stays put."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "seed,location",
    [(1640, "counter"), (1641, "front-left burner"), (1642, "front-right burner")],
)
def test_lift_clear_of_real_cookware(seed, location):
    st = build_station(seed, **tasks.resolve("uncover_pot", "pot_lid", seed))
    assert location in st.instruction
    assert st.items == st.bodies == ("pot_lid", "pot")
    assert st.pot.asset.movable and st.object.asset.movable
    assert st.object.asset.parts[0].mass == pytest.approx(st.spec.mass)
    assert st.object.asset.name == st.pot.asset.name + "_lid"
    if "burner" in location:
        oven = next(p for p in st.places if p.name == "oven")
        point = oven.interaction_points()["pan_" + location.split()[0].replace("-", "_")]
        np.testing.assert_allclose(st.object.center, point + [0, 0, st.spec.seat], atol=1e-8)
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    assert result["events"]["grasp"] < result["events"]["lift"] < result["events"]["goal"]
    assert result["final_delta_m"][2] >= tasks.LIFT_M
    assert result["lid_clearance_m"] >= 0.005
    assert result["pot_shift_m"] <= tasks.MAX_SHIFT_M
    assert st.steps % 25 == 0
    assert (data["jaw_n"][-tasks.HOLD_TICKS :, 0] > 0.2).all()
    assert (data["support_n"][-tasks.HOLD_TICKS :, 0] < 0.1).all()

    # A successful vertical lift alone still leaves the vessel covered.
    above = data["position"].copy()
    above[:, 0, :2] = above[0, 0, :2]
    assert st.score(dict(data, position=above))["failure"] == "lid_not_clear"
    dragged = data["position"].copy()
    dragged[-1, 1, 0] += 0.015
    assert st.score(dict(data, position=dragged))["failure"] == "pot_disturbed"
    jaw = data["jaw_n"].copy()
    jaw[-100, 0, 1] = 0
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "lost_lid"
    assert st.score(dict(data, jaw_n=jaw * 0))["failure"] == "no_grasped_lift"
    assert st.score(dict(data, support_n=data["support_n"] * 0))["failure"] == "lid_not_seated"
    swing = data["velocity"].copy()
    swing[-1, 0, 1] = 0.05
    assert st.score(dict(data, velocity=swing))["failure"] == "lid_not_steady"
    offset = data["q"].copy()
    offset[result["events"]["grasp"]] = st.start
    assert st.score(dict(data, q=offset))["failure"] == "missed_knob"
