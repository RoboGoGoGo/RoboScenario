"""Check drawer retrieval against measured state, forces and camera visibility."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station


def test_retrieval_coverage_starts_at_drawer_open():
    item, tool = "drawers.drawer_2", "pbr_swivel_peeler"
    frames = [
        dict(tick=i, sensors={"onboard": {"visible_pixels": {item: 100, tool: count}}})
        for i, count in enumerate([0, 0, 9, 8, 8, 8, 8, 8])
    ]
    trial = dict(
        frames=frames,
        frames_without_coverage={item: 0, tool: 2},
        outcome={"passed": True, "source": "drawer", "step_ticks": [2, 3, 4, 5]},
    )
    assert covered(trial, item, (item, tool))
    frames[3]["sensors"]["onboard"]["visible_pixels"][tool] = 0
    assert not covered(trial, item, (item, tool))


def test_retrieve_peeler():
    action, seed = "retrieve_peeler", 3201
    station = build_station(seed, **tasks.resolve(action, "peeler", seed))
    assert station.torso_locked and station.drive is None
    assert len(tasks.task_steps(action)) == 4
    data = trials.execute(station)
    outcome = station.score(data)
    assert outcome["passed"], outcome
    opened, lift, carry, placed = outcome["step_ticks"]
    assert 0 < opened < lift < carry < placed <= station.steps
    assert outcome["placement_error_m"] < 0.025
    assert not np.any(data["effort"][:, :3])
    for field, index in (
        ("jaw_n", (slice(None, opened), 0)),
        ("jaw_n", (lift, 1)),
        ("travel", carry),
        ("support_n", slice(carry, placed)),
        ("support_n", -1),
    ):
        altered = data[field].copy()
        altered[index] = 0
        assert not station.score({**data, field: altered})["passed"], (field, index)
