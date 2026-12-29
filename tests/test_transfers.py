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
