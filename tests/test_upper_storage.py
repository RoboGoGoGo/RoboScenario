"""Countertop storage requires door, cup and chassis motion."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "action, key, seed, fixture, retreat",
    [
        ("store_cup", "cup", 3300, "wall_cabinet", 0.40),
        ("load_microwave", "ramekin", 3528, "microwave", 0.35),
    ],
)
def test_storage_from_counter(action, key, seed, fixture, retreat):
    station = build_station(seed, **tasks.resolve(action, key, seed))
    assert station.component[0].asset.name == fixture
    assert len(tasks.task_steps(action)) == 5
    support = next(p for p in station.places if p.name == station.pickup_support)
    assert support.asset.name in {"drawers", "cabinet"}
    payload = next(p for p in station.places if p.name == station.bodies[0])
    assert payload.center[2] == pytest.approx(support.bounds[1, 2])
    data = trials.execute(station)
    outcome = station.score(data)
    assert outcome["passed"], outcome
    opened, lift, approach, place, closed = outcome["step_ticks"]
    assert 0 < opened < lift < approach < place < closed <= station.steps
    assert outcome["base_excursion_m"] > retreat
    if fixture == "microwave":
        assert station.component[1].axis[2] == 1
        assert outcome["peak_angle_rad"] >= np.deg2rad(80)
        assert outcome["placement_error_m"] < 0.01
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


def test_opposite_microwave_reflects_every_joint():
    from roboassets import Place
    from roboassets.appliances import microwave

    from roboscenario.kitchen.microwave_storage import _opposite

    unit = Place("microwave", microwave())
    reflected = _opposite(unit).asset
    mirror = np.diag([-1, 1, 1, 1])
    for original, other in zip(unit.asset.joints, reflected.joints, strict=True):
        assert other.name == original.name
        q = original.travel / 3
        np.testing.assert_allclose(other.transform(q), mirror @ original.transform(q) @ mirror)
        np.testing.assert_allclose(other.handle, mirror[:3, :3] @ original.handle)
