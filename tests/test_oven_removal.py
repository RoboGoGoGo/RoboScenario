"""A free pan leaves the upper rack and settles on a kitchen counter."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.station import build_station


def test_remove_oven_pan():
    seed = 3601
    st = build_station(seed, **tasks.resolve("remove_oven_pan", "pan", seed))
    oven, door = st.component
    rack = next(p for p in oven.asset.parts if p.name == "tray_1")
    assert st.pan.center[2] == pytest.approx(oven.center[2] + rack.center[2] + rack.half[2])
    assert st.receiver.asset.name in {"cabinet", "drawers"}
    assert st.receiver.bounds[1, 2] == pytest.approx(st.landing[2])
    assert len(tasks.task_steps("remove_oven_pan")) == 5
    data = trials.execute(st)
    result = st.score(data)
    assert result["passed"], result
    opened, lift, withdraw, place, close = result["step_ticks"]
    assert 0 < opened < lift < withdraw < place < close <= st.steps
    assert result["peak_angle_rad"] >= np.deg2rad(80)
    assert result["placement_error_m"] < 0.01
    for key, sl in (
        ("jaw_n", (slice(None, opened), 0)),
        ("jaw_n", (withdraw, 1)),
        ("support_n", slice(withdraw, place)),
        ("support_n", close),
        ("edge_n", slice(None)),
    ):
        altered = data[key].copy()
        altered[sl] = 0
        assert not st.score({**data, key: altered})["passed"], (key, sl)
