"""Drawers open and close from measured gripper contact, including in saved replays."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import scene_trials, tasks
from roboscenario.collect import collection_seeds
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station
from roboscenario.scene_trials import replay_motion
from roboscenario.sensor_sources import KitchenArm


@pytest.mark.parametrize("action", ["open", "close"])
def test_drawer_rounds_balance_levels_and_vary_the_kitchen(action):
    rows = [tasks.shuffle(s, action) for s in collection_seeds(2**32 - 3, 10, action)]
    for i in range(0, 10, 2):
        assert {r["object"] for r in rows[i : i + 2]} == {"top_drawer", "middle_drawer"}
    assert len({r["scene"] for r in rows}) == 10
    assert len({r["design"]["recipe"]["size"] for r in rows}) == 5


def test_open_requires_a_sustained_grasp_and_release():
    seed = 700
    recipe = tasks.shuffle(seed, "open")
    assert recipe["object"] == "middle_drawer"
    # An older recording with this seed explicitly requested the top level.
    source, instruction, _, result = scene_trials.execute(
        recipe["scene"],
        "open",
        "teacher",
        seed=seed,
        design=recipe["design"],
        object="top_drawer",
        cooking=True,
    )
    assert "top drawer" in instruction
    s, data = source.bench, source.arrays
    assert result["passed"], result
    events = result["events"]
    assert events["grasp"] < events["open"] < events["release"]
    assert 0.17 < result["drawer_travel_m"] < s.component[1].travel
    assert result["other_shift_m"] == 0
    assert s.bodies
    # The slide and its loose contents move together in 3D replay.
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


def test_close_middle_drawer_requires_grasp_release_and_withdrawal():
    seed = 813
    s = build_station(seed, **tasks.resolve("close", "middle_drawer", seed))
    data = trials.execute(s)
    result = outcomes.score(s, data)
    assert result["passed"], result
    events = result["events"]
    assert events["grasp"] < events["close"] < events["release"]
    assert s.item.endswith(".drawer_1") and "middle drawer" in s.instruction
    assert result["withdrawal_m"] >= 0.05
    assert 0.13 <= data["travel"][0] == s.opening <= 0.215
    assert result["drawer_travel_m"] <= 0.005
    assert s.bodies
    poses = replay_motion(KitchenArm(s, data), s.steps, stride=s.steps)
    for link in [s.item, *(name + ".body" for name in s.bodies)]:
        first, last = np.array(poses[link])[:, 3::4]
        np.testing.assert_allclose(last - first, s.handle - s.initial_handle, atol=0.005)

    def failure(**changes):
        return outcomes.score(s, {**data, **changes})["failure"]

    assert failure(travel=np.zeros_like(data["travel"])) == "invalid_opening"
    assert failure(travel=np.full_like(data["travel"], s.opening)) == "lost_handle"
    jaw = data["jaw_n"].copy()
    jaw[500, 0, 1] = 0
    assert failure(jaw_n=jaw) == "lost_handle"
    drift = data["travel"].copy()
    drift[events["release"] + 5] = 0.01
    assert failure(travel=drift) == "drawer_not_settled"
    q = data["q"].copy()
    q[-1] = q[events["release"]]
    assert failure(q=q) == "no_withdrawal"
