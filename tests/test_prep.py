"""The three recordings must change the item and carry, independent of finish."""

import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.jobs import JOBS
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("action", JOBS)
def test_job_targets_and_steps(action):
    job = JOBS[action]
    assert len(set(job.objects)) == 3
    assert [tasks.shuffle(i, action)["object"] for i in range(3)] == list(job.objects)
    assert tasks.task_steps(action) == job.steps
    for key in job.objects:
        spec = tasks.resolve(action, key)
        assert spec["target"].asset == key
        assert spec["transfer"] == action


@pytest.mark.parametrize(
    "action,seed",
    [
        ("lay_spoon", 8205),
        ("prepare_peeler", 8502),
        ("store_sponge", 8805),
        ("lay_napkin", 9015),
        ("return_soap", 9120),
        ("tea_for_one", 9201),
        ("prepare_dip", 9348),
        ("pack_lunch", 9405),
        ("clear_prep_board", 9522),
        ("order_tins", 9609),
        ("cup_on_saucer", 6702),
        ("fetch_spice", 7302),
        ("chill_can", 7803),
        ("serve_cream", 7005),
        ("stand_egg", 6201),
        ("empty_fruit_bowl", 5601),
        ("select_middle", 5403),
        ("load_ramekin", 6504),
        ("plate_muffin", 6603),
    ],
)
def test_prep_geometry(action, seed):
    station = build_station(
        seed, **tasks.resolve(action, tasks.shuffle(seed, action)["object"], seed)
    )
    assert station.item == station.items[0]
    assert len(station.items) == (2 if len(tasks.task_steps(action)) == 4 else 1)
    assert station.pickup_support in {p.name for p in station.places}
    assert len(station.places) == len(set(p.name for p in station.places))
    assert station.torso_locked
    assert station.hold == (station.destination is None)
