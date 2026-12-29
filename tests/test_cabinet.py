"""A hinged door is driven by measured finger forces on the rotating pull."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.collect import collection_seeds
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station
from roboscenario.scene_trials import replay_motion
from roboscenario.sensor_sources import KitchenArm


@pytest.mark.parametrize("action", ["open_cabinet", "close_cabinet"])
def test_cabinet_collection_balances_hinges(action):
    rows = [tasks.shuffle(s, action) for s in collection_seeds(1100, 10, action)]
    assert len({row["scene"] for row in rows}) == 10
    assert sum(row["object"] == "left_hinged_cabinet" for row in rows) == 5


@pytest.mark.parametrize(
    "seed,action,axis",
    [
        (1100, "open_cabinet", 1),
        (1131, "close_cabinet", -1),
        (1300, "open_microwave", -1),
        (1310, "close_microwave", -1),
        (1410, "open_dishwasher", 0),
        (1420, "close_dishwasher", 0),
        (1440, "open_oven", 0),
        (1450, "close_oven", 0),
        (1500, "open_refrigerator", 1),
        (1510, "close_refrigerator", 1),
        (1520, "open_freezer", -1),
        (1531, "close_freezer", -1),
    ],
)
def test_door_hinge_grasp_release_and_replay(seed, action, axis):
    obj = tasks.shuffle(seed, action)["object"]
    station = build_station(seed, **tasks.resolve(action, obj, seed))
    bank, joint = station.component
    assert joint.axis[2] == axis
    if obj in ("dishwasher", "oven"):
        assert joint.axis[0] == 1 and joint.spring is not None
        assert station.item == f"{obj}.door"
        assert station.closing == action.startswith("close_")
        assert next(p for p in station.places if p.name == bank.name) is bank
    if obj in ("freezer", "refrigerator"):
        leaf = "door" if obj == "freezer" else "door_right"
        assert station.item == f"refrigerator_side_by_side.{leaf}"
        assert not any(p.name.startswith("refrigerator_french_door") for p in station.places)
    if obj == "microwave":
        assert station.item == "microwave.door"
        assert sum(p.asset.name == "microwave" for p in station.places) == 1
        assert bank.bounds[0, 2] == pytest.approx(0.9144)
        assert station.closing == (action == "close_microwave")
        assert station.instruction.startswith(action.split("_")[0].capitalize())
    data = trials.execute(station)
    result = outcomes.score(station, data)
    assert result["passed"], result
    assert result["withdrawal_m"] >= 0.05
    event = action.split("_")[0]
    e = result["events"]
    if obj in ("dishwasher", "oven") and event == "open":
        assert e["grasp"] < e["pull"] < e["release"] < e["open"]
        assert not (data["jaw_n"][e["release"] :] > 0.1).any()
    else:
        assert e["grasp"] < e[event] < e["release"]
    if event == "open" and obj in ("dishwasher", "oven", "microwave"):
        assert result["door_angle_rad"] >= np.deg2rad(80)
    if obj in ("freezer", "refrigerator"):
        assert not np.any(data["other_drawers"])
        moved = {**data, "other_drawers": data["other_drawers"] + 0.1}
        assert outcomes.score(station, moved)["failure"] == "other_door_moved"
        assert result["peak_angle_rad"] >= np.deg2rad(75)
    start, end = data["travel"][[0, -1]]
    assert start == station.opening
    assert abs(end - start) >= np.deg2rad(30)
    source = KitchenArm(station, data)
    poses = replay_motion(source, station.steps, stride=station.steps)
    for frame, q in zip(poses[station.item], (start, end), strict=True):
        np.testing.assert_allclose(
            np.array(frame).reshape(3, 4), (bank.root @ joint.transform(q))[:3], atol=1e-6
        )
    jaw = data["jaw_n"].copy()
    jaw[505, 0, 0] = 0
    assert outcomes.score(station, {**data, "jaw_n": jaw})["failure"] == "lost_handle"
    gap = data["travel"].copy()
    gap[-1] = start
    assert outcomes.score(station, {**data, "travel": gap})["failure"] == "door_not_settled"
    still = trials.run_controller(station, "stationary")
    assert not outcomes.score(station, still)["passed"]


@pytest.mark.parametrize(
    "action", ["open_refrigerator", "close_refrigerator", "open_freezer", "close_freezer"]
)
def test_full_width_bays_cycle_across_three_trials(action):
    rows = [tasks.shuffle(s, action) for s in collection_seeds(1500, 3, action)]
    assert len({r["scene"] for r in rows}) == 3
    sizes = [r["design"]["recipe"]["size"] for r in rows]
    assert set(sizes[:2]) == {"grand", "generous"}
    assert sizes[2] in sizes[:2]


@pytest.mark.parametrize("seed,appliance", [(1830, "oven"), (1840, "dishwasher")])
def test_push_closes_wide_open_appliance(seed, appliance):
    action = f"close_{appliance}_wide"
    station = build_station(seed, **tasks.resolve(action, appliance, seed))
    trace = trials.execute(station)
    result = outcomes.score(station, trace)
    assert result["passed"], result
    assert trace["travel"][0] >= np.deg2rad(80)
    assert result["door_angle_rad"] <= np.deg2rad(1)
    events = result["events"]
    assert events["push"] < events["release"] < events["close"]
    assert not outcomes.score(station, {**trace, "jaw_n": np.zeros_like(trace["jaw_n"])})["passed"]
    assert not outcomes.score(station, trials.run_controller(station, "stationary"))["passed"]


def test_door_travel_survives_wheel_state_extraction():
    from roboscenario.kitchen import DT
    from roboscenario.kitchen.drive import StraightDrive

    station = build_station(1500, **tasks.resolve("open_refrigerator", "refrigerator", 1500))
    station.drive = StraightDrive(station.arm)
    bank, _ = station.component
    session = station.drive.arm.connect(
        [station.arm.base, bank],
        pose=dict(zip(station.model.joint_names, station.start, strict=True)),
        dt=DT,
    )
    station.world, station.contact_parts = session.world, session.contact_parts
    station.initial = session.world.state_dict()
    trace = trials.execute(station)
    assert trace["travel"].shape == (station.steps + 1,)
    assert trace["travel"][0] == 0
    assert trace["travel"][-1] >= station.goal_angle
    np.testing.assert_array_equal(
        trials.execute(station, efforts=trace["effort"])["travel"], trace["travel"]
    )
