"""Two independent pickups with a single continuous command stream."""

import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.station import build_station
from roboscenario.kitchen.trials import execute


def test_clear_two_mugs():
    st = build_station(3100, **tasks.resolve("clear_two_mugs", "mugs", 3100))
    assert len(st.items) == len(st.bodies) == 2
    assert not st.drive and st.torso_locked
    data = execute(st)
    outcome = st.score(data)
    assert outcome["passed"], outcome
    a, b, c, d = outcome["step_ticks"]
    assert 0 < a < b < c < d <= st.steps
    for field, index in (
        ("support_n", (slice(c, None), 0)),
        ("jaw_n", (slice(c, d), 1)),
        ("jaw_n", (slice(a, b), 0)),
    ):
        changed = data[field].copy()
        changed[index] = 0
        assert not st.score({**data, field: changed})["passed"]
