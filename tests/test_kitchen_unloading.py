"""Retrieval requires a supported start, an unbroken grasp and a stable destination."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "action,seed,source,steps",
    [
        ("unload_dishwasher", 3703, "dishwasher_rack", 7),
        ("retrieve_cup", 3801, "upper_cabinet", 5),
        ("unload_microwave", 3903, "microwave", 5),
    ],
)
def test_unload(action, seed, source, steps):
    args = tasks.resolve(action, tasks.shuffle(seed, action)["object"], seed)
    station = build_station(seed, **args)
    assert station.pickup_support == station.component[0].name
    assert station.destination == "counter"
    data = trials.execute(station)
    result = station.score(data)
    assert result["passed"], result
    assert result["source"] == source
    ticks = result["step_ticks"]
    assert len(ticks) == len(tasks.task_steps(action)) == steps
    assert np.all(np.diff(ticks) > 0)
    events = result["events"]
    assert events["grasp"] < events["lift"] < events["land"] < events["place"]
    assert result["placement_error_m"] < 0.025
    assert abs(data["travel"][-1]) < np.deg2rad(1)
    for field, index in (
        ("jaw_n", (events["lift"], 1)),
        ("support_n", slice(events["place"], None)),
        ("travel", slice(None)),
    ):
        edited = data[field].copy()
        edited[index] = 0
        assert not station.score({**data, field: edited})["passed"]


def test_unloading_visibility_includes_counter_after_retraction():
    items = ("dishwasher.door", "side_plate", "dishwasher.rack")
    frames = [
        dict(
            tick=t,
            sensors={
                "onboard": dict(
                    visible_pixels=dict(
                        zip(items, (20, 12 if t >= 2 else 0, 10 if 1 <= t <= 6 else 0), strict=True)
                    )
                )
            },
        )
        for t in range(9)
    ]
    trial = dict(
        outcome=dict(
            passed=True, source="dishwasher_rack", step_ticks=list(range(1, 8)), rack_opening_m=0.30
        ),
        frames=frames,
        frames_without_coverage={items[0]: 0},
    )
    assert covered(trial, items[0], items)
    frames[-1]["sensors"]["onboard"]["visible_pixels"]["side_plate"] = 0
    assert not covered(trial, items[0], items)
