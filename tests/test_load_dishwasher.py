"""One continuous door, rack, plate and door trial."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station
from roboscenario.sensor_sources import KitchenArm


def test_load_from_counter_and_close():
    n = 3402
    station = build_station(n, **tasks.resolve("load_dishwasher", "plate", n))
    washer = station.component[0].asset
    assert {"door", "rack", "upper_rack", "spray_arm", "press_key_4"} <= {
        joint.name for joint in washer.joints
    }
    counter = next(p for p in station.places if p.name == station.pickup_support)
    assert counter.asset.name == "cabinet"
    cap = next(p for p in counter.asset.parts if p.name == "cap")
    assert station.plate.center[2] == pytest.approx(counter.center[2] + cap.center[2] + cap.half[2])
    data = trials.execute(station)
    result = station.score(data)
    assert result["passed"], result
    steps = result["step_ticks"]
    assert len(steps) == len(tasks.task_steps("load_dishwasher")) == 7
    assert all(a < b for a, b in zip(steps, steps[1:]))
    assert result["peak_angle_rad"] > np.deg2rad(80)
    assert result["rack_opening_m"] > 0.28
    assert np.max(abs(data["q"][:, :2])) < 1e-6
    scene = KitchenArm(station, data)
    for tick in (0, steps[1], steps[-1]):
        _, pose, _ = scene.pose(tick, None)
        assert set(pose) == set(station.model.joint_names)
        for key, travel in (("door", data["travel"]), ("rack", data["other_drawers"][:, 0])):
            assert scene.state[scene.world.key("dishwasher." + key, "q")] == travel[tick]
    for key, sl in (
        ("jaw_n", (slice(None, steps[0]), 0)),
        ("jaw_n", (slice(None, steps[1]), 2)),
        ("jaw_n", (steps[3], 1)),
        ("support_n", slice(steps[3], steps[4])),
        ("jaw_n", (slice(steps[4], None), 2)),
        ("edge_n", slice(None)),
        ("other_drawers", slice(None)),
    ):
        altered = data[key].copy()
        altered[sl] = 0
        assert not station.score({**data, key: altered})["passed"], (key, sl)


def test_dishwasher_requires_plate_and_rack_when_accessible():
    items = ("dishwasher.door", "side_plate", "dishwasher.rack")
    frames = []
    for tick in range(8):
        view = dict(
            visible_pixels=dict(
                zip(items, (20, 12 if tick <= 5 else 0, 10 if 1 <= tick <= 6 else 0), strict=True)
            )
        )
        frames.append(dict(tick=tick, sensors={"onboard": view}))
    trial = dict(
        outcome=dict(passed=True, step_ticks=list(range(1, 8)), rack_opening_m=0.30),
        frames=frames,
        frames_without_coverage={items[0]: 0},
    )
    assert covered(trial, items[0], items)
    for name, tick in ((items[1], 0), (items[1], 5), (items[2], 1), (items[2], 6)):
        pixels = frames[tick]["sensors"]["onboard"]["visible_pixels"]
        previous = pixels[name]
        pixels[name] = 0
        assert not covered(trial, items[0], items)
        pixels[name] = previous


@pytest.mark.parametrize("side", [-1, 1])
def test_review_faces_plate_when_destination_is_missing(side):
    from types import SimpleNamespace

    from roboscenario.kitchen.cameras import transfer_view

    # Saved trial outcomes may only identify the moving links.
    unit = SimpleNamespace(name="dishwasher", center=np.array([side * 0.575, -0.96, 0.23]))
    items = {"dishwasher.door": 0, "side_plate": 62, "dishwasher.rack": 61}
    direction, target = transfer_view([unit], np.eye(4), items, None)
    assert direction == side and 0 < side * target[0] < abs(unit.center[0])
