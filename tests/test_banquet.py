"""Full dinner service uses the existing furniture and physical food layers."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.banquet import check_service
from roboscenario.kitchen.banquet_jobs import BANQUET
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "job,seed",
    [
        *zip(BANQUET, (19302, 19402, 19502, 19605, 19705, 19823, 19908), strict=True),
        (BANQUET[-1], 19915),
        (BANQUET[-2], 19804),
    ],
    ids=[*(job.name for job in BANQUET), "dessert_change_opposite", "caprese_from_left"],
)
def test_dinner_service(job, seed):
    scene = build_station(seed, **tasks.resolve(job.name, job.objects[seed % 3], seed))
    assert scene.support in {"dining_table", "table"}
    assert len(scene.items) == len(job.moves) >= 4
    assert len(set(scene.items)) == len(scene.items)
    assert len(job.steps) == 2 * len(scene.items)
    assert scene.torso_locked
    objects = {p.name: p for p in scene.places}
    table = objects[scene.support]
    assert sum(p.asset.name in {"dining_table", "table"} for p in scene.places) == 1
    goals = np.array(scene.goals)
    assert (goals[:, :2] > table.bounds[0, :2]).all()
    assert (goals[:, :2] < table.bounds[1, :2]).all()

    f = scene.arm.base.root
    fixtures = {name: (p.root[:3, 3] - f[:3, 3]) @ f[:3, :3] for name, p in objects.items()}
    local = (goals - f[:3, 3]) @ f[:3, :3]
    check_service(job, local, fixtures)
    with pytest.raises(ValueError):
        check_service(job, local[::-1], fixtures)
    with pytest.raises(ValueError):
        check_service(job, local[:-1], fixtures)
    with pytest.raises(ValueError):
        check_service(job, local + [0.05, 0, 0], fixtures)

    if job.goal not in {"return_tray", "dessert_change"}:
        for item, goal in zip(scene.items, local, strict=True):
            assert fixtures[item][1] > goal[1] + 0.17

    if job.goal == "waffle_pair":
        assert scene.layers == {2: 0, 3: 1}
        for child, parent in scene.layers.items():
            shape = objects[scene.items[parent]].asset
            np.testing.assert_allclose(
                local[child] - local[parent], [0, 0, shape.parts[0].size[-1]], atol=1e-6
            )
        local[2, 2] = local[0, 2]
        with pytest.raises(ValueError, match="Topping"):
            check_service(job, local, fixtures)
    elif job.goal == "caprese_board":
        lens = next(sensor for sensor in scene.arm.base.asset.sensors if sensor.name == "onboard")
        assert lens.eye_m[0] > 0
    elif job.goal == "dessert_change":
        # The new dish reuses the place cleared in the first move.
        np.testing.assert_allclose(local[2, :2], fixtures[scene.items[0]][:2], atol=1e-6)
        assert abs(fixtures[scene.items[1]][0] - fixtures["returns"][0]) > 0.125
        lens = next(sensor for sensor in scene.arm.base.asset.sensors if sensor.name == "onboard")
        assert lens.eye_m[0] * fixtures[scene.items[2]][0] > 0
