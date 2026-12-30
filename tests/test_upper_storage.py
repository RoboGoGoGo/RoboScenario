"""Storage in a wall cabinet requires door, cup and chassis motion."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.station import build_station


def test_store_cup_from_counter():
    seed = 3300
    station = build_station(seed, **tasks.resolve("store_cup", "cup", seed))
    assert station.component[0].asset.name == "wall_cabinet"
    assert len(tasks.task_steps("store_cup")) == 5
    support = next(p for p in station.places if p.name == station.pickup_support)
    assert support.asset.name in {"drawers", "cabinet"}
    assert station.cup.center[2] == pytest.approx(support.bounds[1, 2])
    data = trials.execute(station)
    outcome = station.score(data)
    assert outcome["passed"], outcome
    opened, lift, approach, place, closed = outcome["step_ticks"]
    assert 0 < opened < lift < approach < place < closed <= station.steps
    assert outcome["base_excursion_m"] > 0.40
    assert data["travel"][0] == 0 and abs(data["travel"][-1]) < np.deg2rad(1)
    for field, index in (
        ("jaw_n", (slice(None, opened), 0)),
        ("q", (slice(opened, lift), slice(0, 2))),
        ("jaw_n", (lift, 1)),
        ("support_n", slice(approach, place)),
        ("travel", place),
        ("q", (slice(place, closed), slice(0, 2))),
    ):
        altered = data[field].copy()
        altered[index] = 0
        assert not station.score({**data, field: altered})["passed"], (field, index)
