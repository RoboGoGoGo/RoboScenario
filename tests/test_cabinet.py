"""A hinged cabinet is driven by measured finger forces on the rotating pull."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.collect import collection_seeds
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station
from roboscenario.scene_trials import replay_motion
from roboscenario.sensor_sources import KitchenArm


@pytest.mark.parametrize("action", ["open_cabinet", "close_cabinet"])
def test_cabinet_collection_balances_hinges(action):
    rows = [tasks.shuffle(s, action) for s in collection_seeds(1100, 10, action)]
    assert len({row["scene"] for row in rows}) == 10
    assert sum(row["object"] == "left_hinged_cabinet" for row in rows) == 5


@pytest.mark.parametrize(
    "seed,action,axis", [(1100, "open_cabinet", 1), (1131, "close_cabinet", -1)]
)
def test_cabinet_hinge_grasp_release_and_replay(seed, action, axis):
    obj = tasks.shuffle(seed, action)["object"]
    station = build_station(seed, **tasks.resolve(action, obj, seed))
    bank, joint = station.component
    assert joint.axis[2] == axis
    data = trials.execute(station)
    result = outcomes.score(station, data)
    assert result["passed"], result
    assert result["withdrawal_m"] >= 0.05
    event = action.split("_")[0]
    e = result["events"]
    assert e["grasp"] < e[event] < e["release"]
    start, end = data["travel"][[0, -1]]
    assert start == station.opening
    assert abs(end - start) >= np.deg2rad(30)
    source = KitchenArm(station, data)
    poses = replay_motion(source, station.steps, stride=station.steps)
    for frame, q in zip(poses[station.item], (start, end), strict=True):
        np.testing.assert_allclose(
            np.array(frame).reshape(3, 4), (bank.root @ joint.transform(q))[:3], atol=1e-6
        )
    jaw = data["jaw_n"].copy()
    jaw[505, 0, 0] = 0
    assert outcomes.score(station, {**data, "jaw_n": jaw})["failure"] == "lost_handle"
    gap = data["travel"].copy()
    gap[-1] = start
    assert outcomes.score(station, {**data, "travel": gap})["failure"] == "door_not_settled"
    still = trials.run_controller(station, "stationary")
    assert not outcomes.score(station, still)["passed"]
