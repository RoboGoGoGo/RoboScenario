"""The two freezer tasks start on opposite sides of a closed upright door."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "task,seed,source,goal",
    [
        ("stock_freezer", 4500, "counter", "freezer_shelf"),
        ("retrieve_frozen_food", 4601, "freezer_shelf", "counter"),
    ],
)
def test_freezer_transfer(task, seed, source, goal):
    key = tasks.shuffle(seed, task)["object"]
    st = build_station(seed, **tasks.resolve(task, key, seed))
    cabinet, door = st.component
    assert cabinet.asset.name == "upright_freezer"
    assert [j.name for j in cabinet.asset.joints] == [door.name]
    assert st.destination == goal
    assert st.bodies == (tasks.resolve(task, key, seed)["target"].asset,)
    assert (st.pickup_support == cabinet.name) == (source == "freezer_shelf")
    data = trials.execute(st)
    r = st.score(data)
    assert r["passed"], r
    assert r["source"] == source and r["destination"] == goal
    assert len(r["step_ticks"]) == len(tasks.task_steps(task)) == 5
    assert np.all(np.diff(r["step_ticks"]) > 0)
    grasp, land = r["events"]["grasp"], r["events"]["land"]
    assert np.all(data["jaw_n"][grasp:land, 1] > 0.2)
    assert data["travel"][0] == 0 and abs(data["travel"][-1]) < np.deg2rad(1)
    broken = data["jaw_n"].copy()
    broken[(grasp + land) // 2, 1] = 0
    assert not st.score({**data, "jaw_n": broken})["passed"]
