"""Physical placement tasks must release on the intended surface and back away."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "action,seed",
    [
        ("put_tomato_in_bowl", 2300),
        ("put_mug_in_sink", 2400),
        ("put_mug_in_sink", 2401),
        ("put_mug_in_sink", 2402),
        ("put_utensil_in_drawer", 2504),
        ("put_plate_in_dishwasher", 2600),
        ("put_bottle_in_fridge", 2700),
    ],
)
def test_arm_transfer(action, seed):
    key = tasks.shuffle(seed, action)["object"]
    st = build_station(seed, **tasks.resolve(action, key, seed))
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    assert result["destination"] == st.destination
    assert result["placement_error_m"] < 0.025
    assert st.torso_locked and st.steps % 25 == 0
    np.testing.assert_array_equal(data["effort"][:, :3], 0)
    np.testing.assert_allclose(np.ptp(data["q"][:, :3], axis=0), 0, atol=1e-8)
    events = result["events"]
    assert events["lift"] < events["carry"] < events["release"] <= events["place"]
    released = data["jaw_n"].copy()
    released[events["carry"] + 1 :] = 0
    assert outcomes.score(st, dict(data, jaw_n=released))["failure"] == "dropped_object"
    shifted = data["position"].copy()
    shifted[-1, 0, 0] += 0.08
    assert not outcomes.score(st, dict(data, position=shifted))["passed"]


def test_mug_collection_varies_the_grasp_and_transfer():
    from roboscenario.collect import collection_seeds

    action = "put_mug_in_sink"
    seeds = list(collection_seeds(2400, 3, action))
    assert {tasks.sink_mug(n) for n in seeds} == set(tasks.SINK_MUGS)
    paths = []
    for n in seeds:
        st = build_station(n, **tasks.resolve(action, "mug", n))
        item = next(p for p in st.places if p.name == st.item)
        assert item.asset.name == tasks.sink_mug(n)
        paths.append((st.arm.base.root[:3, :3].T @ (st.landing - item.center))[:2])
    assert min(np.linalg.norm(a - b) for i, a in enumerate(paths) for b in paths[:i]) > 0.15


@pytest.mark.parametrize("seed", [2600, 2601, 2602, 2700, 2702, 2703])
def test_load_from_original_kitchen_counter(seed):
    import roboassets as ra

    action = "put_plate_in_dishwasher" if seed < 2700 else "put_bottle_in_fridge"
    target = tasks.shuffle(seed, action)["object"]
    spec = tasks.resolve(action, target, seed)
    original = {p.name: p for p in ra.kitchen(**spec["design"]["recipe"]).places}
    st = build_station(seed, **spec)
    by_name = {p.name: p for p in st.places}
    assert not {"prep_stand", "dish_stand"} & by_name.keys()
    counter = original[st.support]
    assert counter.asset.name == "cabinet"
    np.testing.assert_array_equal(by_name[st.support].root, counter.root)
    cap = next(p for p in counter.asset.parts if p.name == "cap")
    item = by_name[st.item]
    if seed >= 2700:
        head = next(m for m in st.arm.base.asset.sensors if m.name == "onboard")
        pickup = st.arm.base.root[:3, :3].T @ (np.array(item.center) - st.arm.base.center)
        assert head.eye_m[0] * pickup[0] > 0
    local = (counter.root[:3, :3].T @ (item.center - counter.root[:3, 3])) - cap.center
    assert local[2] + item.asset.bounds[0, 2] == pytest.approx(cap.half[2])
    assert np.all(abs(local[:2]) + item.asset.bounds[1, :2] <= cap.half[:2])


def test_dish_stand_uses_drawer_worktop_only_when_needed():
    from dataclasses import replace

    import roboassets as ra

    from roboscenario.kitchen.loading import _counter

    seed, action = 3400, "clean_after_dinner"
    row = tasks.shuffle(seed, action)
    assert row["scene"] == "ranch_corner"
    original = {p.name: p for p in ra.kitchen(**row["design"]["recipe"]).places}
    dishwasher = original["dishwasher"]
    bank, cap, side = _counter(original, dishwasher)
    assert bank.asset.name == "drawers" and side == 1
    route = build_station(seed, **tasks.resolve(action, row["object"], seed))
    _, carry, _, wash = route.stops
    assert wash.pickup_support == bank.name
    installed = next(p for p in route.places if p.name == bank.name)
    np.testing.assert_array_equal(installed.root, bank.root)
    local = (np.linalg.inv(bank.root) @ [*carry.landing, 1])[:3] - cap.center
    assert local[2] == pytest.approx(cap.half[2])
    assert np.all(abs(local[:2]) + wash.plate.asset.bounds[1, :2] <= cap.half[:2])
    assert bank.asset.joints == installed.asset.joints
    assert sum(p.name.startswith("plate_guide_") for p in installed.asset.parts) == 4
    # The seeded stand used to put the rim through the machine at the back.
    coffee = next(p for p in original.values() if p.asset.name == "espresso_machine")
    assert next(p for p in route.places if p.name == coffee.name) == coffee
    np.testing.assert_allclose(wash.plate.center, carry.landing)
    assert np.any(wash.plate.bounds[1] < coffee.bounds[0])
    assert cap.half[0] + local[0] == pytest.approx(0.103)

    # A drawer bank can come first in the room order. A previously
    # reachable cabinet still takes priority for recorded kitchen resets.
    case = replace(bank, name="case", asset=original["cabinet"].asset)
    support, _, _ = _counter({bank.name: bank, case.name: case}, dishwasher)
    assert support is case


def test_drying_stand_keeps_clear_seeded_sites_and_rejects_a_blocked_counter():
    from dataclasses import replace

    import roboassets as ra

    from roboscenario.kitchen.layout import NoWorktopError
    from roboscenario.kitchen.loading import _counter, plate_stand

    recipe = tasks.shuffle(3400, "clean_after_dinner")["design"]["recipe"]
    original = {p.name: p for p in ra.kitchen(**recipe).places}
    bank, cap, side = _counter(original, original["dishwasher"])
    for seed, inset in enumerate((0.142, 0.215, 0.103)):
        _, point = plate_stand({bank.name: bank}, bank, cap, side, seed)
        local = (np.linalg.inv(bank.root) @ [*point, 1])[:3] - cap.center
        assert cap.half[0] + side * local[0] == pytest.approx(inset)

    block = ra.Part("base", (0, 0, 0.10), (*cap.size[:2], 0.20), cap.finish)
    obstacle = ra.Place("obstacle", ra.Asset("obstacle", (block,)), tuple(point), bank.yaw)
    cup = replace(next(p for p in original.values() if p.asset.movable), center=tuple(point))
    places = {p.name: p for p in (bank, obstacle, cup)}
    before = places.copy()
    with pytest.raises(NoWorktopError, match="drying stand"):
        plate_stand(places, bank, cap, side, 3400)
    assert places == before


def test_no_counter_skips_appliance_layout():
    from roboscenario.kitchen.layout import NoWorktopError
    from roboscenario.kitchen.loading import _counter

    with pytest.raises(NoWorktopError, match="adjacent"):
        _counter({}, None)
