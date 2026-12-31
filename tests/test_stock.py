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
    support = next(p for p in st.places if p.name == st.pickup_support)
    assert support.asset.name == "cabinet"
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


def test_stock_trio_changes_the_physical_task_in_fridge_coordinates():
    from roboscenario.collect import collection_seeds
    from roboscenario.kitchen.cameras import transfer_view

    action = "stock_refrigerator"
    fridges, swings, paths, pickup_x = set(), set(), set(), []
    for seed in collection_seeds(2800, 3, action):
        st = build_station(seed, **tasks.resolve(action, "bottle", seed))
        fridge, joint = st.component
        fridges.add(fridge.asset.name)
        swings.add(joint.axis[2])
        x = fridge.root[:3, 0] @ (np.asarray(st.bottle.center) - fridge.center)
        pickup_x.append(x)
        _, focus = transfer_view(st.places, st.arm.base.root, st.items, st.destination)
        assert focus[0] * x > 0
        assert x * joint.axis[2] < 0
        assert st.pickup_support.startswith("cabinet")
        paths.add(round(float(np.ptp(st.drive.travel(st.path))), 2))
    assert len(fridges) == len(paths) == 3
    assert swings == {-1, 1}
    assert np.min(np.diff(sorted(pickup_x))) > 0.10


@pytest.mark.parametrize(
    "seed, reference, model",
    [
        (3406, 3408, "refrigerator_top_freezer"),
        (3407, 3408, "refrigerator_top_freezer"),
        (3408, 3406, "refrigerator_retro"),
    ],
)
def test_retrieval_uses_the_reach_and_release_for_the_available_counter(seed, reference, model):
    # Use one fixed kitchen. The default model for the first seed would
    # open into the worktop. The reference seed already fits it.
    room_seed = 3400 if model == "refrigerator_retro" else seed
    spec = tasks.resolve("retrieve_bottle", "bottle", room_seed)
    station = build_station(seed, **spec, rolling=True)
    expected = build_station(reference, **spec, rolling=True)
    unit, hinge = station.component
    assert unit.asset.name == model
    x = unit.root[:3, 0] @ (station.landing - unit.center)
    assert x * hinge.axis[2] < 0
    assert station.seed == seed and station.design == spec["design"]
    assert station.receiver.name == expected.receiver.name
    np.testing.assert_array_equal(station.landing, expected.landing)
    np.testing.assert_array_equal(station.path, expected.path)
    assert station.moves == expected.moves


def test_retrieve_from_closed_fridge():
    seed = 2900
    st = build_station(seed, **tasks.resolve("retrieve_bottle", "bottle", seed))
    assert st.receiver.asset.name == "cabinet"
    assert st.pickup_support == st.component[0].name
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    opened, lift, approach, placed, closed = result["step_ticks"]
    assert 0 < opened < lift < approach < placed < closed <= st.steps
    assert result["source"] == "refrigerator_shelf" and result["destination"] == "counter"
    support = data["support_n"].copy()
    support[lift:placed] = 0
    assert not outcomes.score(st, dict(data, support_n=support))["passed"]
    assert result["step_targets"] == [st.item, "bottle", "bottle", "bottle", st.item]
    # The bottle can stay hidden until the door opens. Each goal still needs
    # its own recent view, including the approach and the final door closure.
    frames = [
        dict(
            tick=t,
            sensors={"wrist": {"visible_pixels": {st.item: 50, "bottle": 25 if t >= lift else 0}}},
        )
        for t in (0, opened, lift, approach, placed, closed)
    ]
    trial = dict(frames=frames, frames_without_coverage={st.item: 0, "bottle": 2}, outcome=result)
    assert covered(trial, st.item, st.items)
    for frame, target in zip(frames[1:], result["step_targets"], strict=True):
        pixels = frame["sensors"]["wrist"]["visible_pixels"]
        pixels[target] = 0
        assert not covered(trial, st.item, st.items), (frame["tick"], target)
        pixels[target] = 25
