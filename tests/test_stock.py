"""A single continuous door, bottle and wheel trajectory must satisfy all five goals."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station


def test_storage_coverage_follows_bottle_until_it_is_stored():
    items = ("refrigerator.door", "bottle")
    frames = [
        dict(tick=i, sensors={"onboard": {"visible_pixels": {items[0]: 100, "bottle": count}}})
        for i, count in enumerate([9, 0, 9, 8, 8, 8, 0, 0])
    ]
    trial = dict(
        frames=frames,
        frames_without_coverage={items[0]: 0, "bottle": 3},
        outcome={"passed": True, "step_ticks": [2, 3, 4, 5, 7]},
    )
    assert covered(trial, items[0], items)
    frames[4]["sensors"]["onboard"]["visible_pixels"]["bottle"] = 0
    assert not covered(trial, items[0], items)


def test_store_bottle_measures_order_and_rejects_broken_steps():
    seed = 2802
    st = build_station(seed, **tasks.resolve("stock_refrigerator", "bottle", seed))
    assert st.pickup_support == "cabinet"
    assert not {"open_door", "prep_stand"} & {p.name for p in st.places}
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    opened, lift, approach, placed, closed = result["step_ticks"]
    assert 0 < opened < lift < approach < placed < closed <= st.steps
    assert st.steps % 25 == 0
    assert result["placement_error_m"] < 0.025
    assert result["base_excursion_m"] > 0.6
    assert data["travel"][0] == 0 and data["travel"][-1] < np.deg2rad(1)
    assert np.ptp(data["q"][lift:approach, 0]) > 0.2
    for field, index in (
        ("jaw_n", (slice(None, opened), 0)),
        ("jaw_n", (slice(lift, approach), 1)),
        ("q", (slice(lift, placed), slice(0, 2))),
        ("travel", approach),
        ("support_n", -1),
        ("jaw_n", (slice(placed, None), 0)),
    ):
        altered = data[field].copy()
        altered[index] = 0
        assert not outcomes.score(st, {**data, field: altered})["passed"], (field, index)
    replay = trials.execute(st, efforts=data["effort"])
    for field in ("q", "position", "travel", "jaw_n"):
        np.testing.assert_array_equal(replay[field], data[field])
