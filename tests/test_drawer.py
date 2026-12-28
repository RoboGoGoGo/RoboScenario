"""A drawer opens from measured gripper contact, including in saved replays."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.collect import collection_seeds
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station
from roboscenario.scene_trials import replay_motion
from roboscenario.sensor_sources import KitchenArm


def test_drawer_rounds_allow_one_target_and_vary_the_kitchen():
    rows = [tasks.shuffle(s, "open") for s in collection_seeds(2**32 - 3, 10, "open")]
    assert {r["object"] for r in rows} == {"top_drawer"}
    assert len({r["scene"] for r in rows}) == 10
    assert len({r["design"]["recipe"]["size"] for r in rows}) == 5


def test_open_requires_a_sustained_grasp_and_release():
    seed = 700
    s = build_station(seed, **tasks.resolve("open", "top_drawer", seed))
    data = trials.execute(s)
    result = outcomes.score(s, data)
    assert result["passed"], result
    events = result["events"]
    assert events["grasp"] < events["open"] < events["release"]
    assert 0.17 < result["drawer_travel_m"] < s.component[1].travel
    assert result["other_shift_m"] == 0
    assert s.bodies
    # The slide and its loose contents move together in 3D replay.
    source = KitchenArm(s, data)
    poses = replay_motion(source, s.steps, stride=s.steps)
    axis = s.component[0].root[:3, :3] @ s.component[1].axis
    travel = axis * result["drawer_travel_m"]
    for link in [s.item, *(name + ".body" for name in s.bodies)]:
        first, last = np.array(poses[link])[:, 3::4]
        np.testing.assert_allclose(last - first, travel, atol=0.003)
    for start, end in [(0, events["open"]), (500, 510)]:
        forces = data["jaw_n"].copy()
        forces[start:end, 0, 1] = 0
        assert not outcomes.score(s, {**data, "jaw_n": forces})["passed"]
    stuck = data["jaw_n"].copy()
    stuck[events["open"] :] = 1
    assert outcomes.score(s, {**data, "jaw_n": stuck})["failure"] == "no_release"
    drift = data["travel"].copy()
    drift[-1] -= 0.01
    assert outcomes.score(s, {**data, "travel": drift})["failure"] == "drawer_not_settled"
    other = data["other_drawers"].copy()
    other[-1, 0] = 0.1
    assert outcomes.score(s, {**data, "other_drawers": other})["failure"] == "other_drawer_moved"
    weak = trials.run_controller(s, "weak")
    assert not outcomes.score(s, weak)["passed"]
    assert weak["travel"].max() < 0.01
