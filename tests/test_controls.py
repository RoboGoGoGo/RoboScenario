"""A reset or a moving dial without contact must never count as a control input."""

import numpy as np
import pytest

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("action", tasks.CONTROLS)
def test_kitchen_control(action):
    seed = 1740 + 10 * list(tasks.CONTROLS).index(action)
    obj = tasks.shuffle(seed, action)["object"]
    st = build_station(seed, **tasks.resolve(action, obj, seed))
    trace = trials.execute(st)
    result = outcomes.score(st, trace)
    assert result["passed"], result
    assert result["control_output"] != st.output(0.0)
    assert abs(trace["travel"][-1] - st.goal) < 0.005
    for field in ("travel", "jaw_n"):
        no_event = {**trace, field: np.zeros_like(trace[field])}
        assert not outcomes.score(st, no_event)["passed"]
