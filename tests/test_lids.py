"""A free lid must leave the opening while the pot stays put."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "seed,location", [(2000, "counter"), (2001, "front-left"), (2002, "front-right")]
)
def test_lid_lift_stays_above_the_pot(seed, location):
    st = build_station(seed, **tasks.resolve("lift", "pot_lid", seed))
    assert st.vertical and not st.destination and not st.drive
    assert location in st.instruction and "straight up" in st.instruction
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    assert st.steps == 1575
    assert st.torso_locked
    np.testing.assert_array_equal(data["effort"][:, :3], 0)
    np.testing.assert_allclose(np.ptp(data["q"][:, :3], axis=0), 0, atol=1e-8)
    assert (np.abs(data["q"][650, [4, 8]] - data["q"][450, [4, 8]]) > 0.20).all()
    moved = data["q"].copy()
    moved[900, 2] += 0.02
    assert st.score(dict(data, q=moved))["failure"] == "base_or_torso_moved"
    commanded = data["effort"].copy()
    commanded[450, 0] = 0.01
    assert st.score(dict(data, effort=commanded))["failure"] == "base_or_torso_moved"
    assert result["final_delta_m"][2] >= tasks.LIFT_M
    assert result["lateral_drift_m"] < 0.002
    assert result["shifts_m"]["pot"] <= tasks.MAX_SHIFT_M
    assert (data["jaw_n"][-tasks.HOLD_TICKS :, 0] > 0.2).all()
    assert (data["support_n"][-tasks.HOLD_TICKS :, 0] < 0.1).all()
    sideways = data["position"].copy()
    sideways[900:1100, 0, 0] += 0.030
    assert st.score(dict(data, position=sideways))["failure"] == "lid_off_center"
    jaw = data["jaw_n"].copy()
    jaw[-1, 0] = 0
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "lost_lid"


@pytest.mark.parametrize(
    "seed,location",
    [(1640, "counter"), (1641, "front-left burner"), (1642, "front-right burner")],
)
def test_lift_clear_of_real_cookware(seed, location):
    st = build_station(seed, **tasks.resolve("uncover_pot", "pot_lid", seed))
    assert location in st.instruction
    assert st.items == st.bodies == ("pot_lid", "pot")
    assert st.pot.asset.movable and st.object.asset.movable
    assert st.object.asset.parts[0].mass == pytest.approx(st.spec.mass)
    assert st.object.asset.name == st.pot.asset.name + "_lid"
    if "burner" in location:
        oven = next(p for p in st.places if p.name == "oven")
        point = oven.interaction_points()["pan_" + location.split()[0].replace("-", "_")]
        np.testing.assert_allclose(st.object.center, point + [0, 0, st.spec.seat], atol=1e-8)
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    assert result["events"]["grasp"] < result["events"]["lift"] < result["events"]["goal"]
    assert result["final_delta_m"][2] >= tasks.LIFT_M
    assert result["lid_clearance_m"] >= 0.005
    assert result["pot_shift_m"] <= tasks.MAX_SHIFT_M
    assert st.steps % 25 == 0
    assert (data["jaw_n"][-tasks.HOLD_TICKS :, 0] > 0.2).all()
    assert (data["support_n"][-tasks.HOLD_TICKS :, 0] < 0.1).all()

    # A successful vertical lift alone still leaves the vessel covered.
    above = data["position"].copy()
    above[:, 0, :2] = above[0, 0, :2]
    assert st.score(dict(data, position=above))["failure"] == "lid_not_clear"
    dragged = data["position"].copy()
    dragged[-1, 1, 0] += 0.015
    assert st.score(dict(data, position=dragged))["failure"] == "pot_disturbed"
    jaw = data["jaw_n"].copy()
    jaw[-100, 0, 1] = 0
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "lost_lid"
    assert st.score(dict(data, jaw_n=jaw * 0))["failure"] == "no_grasped_lift"
    assert st.score(dict(data, support_n=data["support_n"] * 0))["failure"] == "lid_not_seated"
    swing = data["velocity"].copy()
    swing[-1, 0, 1] = 0.05
    assert st.score(dict(data, velocity=swing))["failure"] == "lid_not_steady"
    offset = data["q"].copy()
    offset[result["events"]["grasp"]] = st.start
    assert st.score(dict(data, q=offset))["failure"] == "missed_knob"


@pytest.mark.parametrize(
    "seed,side,mode",
    [(1905, "right", "arm_only"), (1906, "left", "arm_only"), (1907, "right", "arm_and_base")],
)
def test_lift_transport_lower_and_release(seed, side, mode):
    st = build_station(seed, **tasks.resolve("place_lid", "pot_lid", seed))
    assert "to the " + side in st.instruction
    assert st.receiver.asset.name == "heat_trivet"
    assert st.receiver.name in st.items
    data = trials.execute(st)
    result = st.score(data)
    assert result["passed"], result
    assert result["placement_side"] == side and result["action_mode"] == mode
    assert result["placement_error_m"] < 0.003
    assert result["peak_rise_m"] >= tasks.LIFT_M
    assert result["final_delta_m"][2] < 0
    # Right is negative local X for an operator facing forward along -Y.
    x = st.arm.base.root[:3, 0] @ result["final_delta_m"]
    assert (x < -0.28) if side == "right" else (x > 0.28)
    events = result["events"]
    assert events["grasp"] < events["lift"] < events["carry"] < events["release"] <= events["goal"]
    assert (data["support_n"][-tasks.HOLD_TICKS :, 0] > 0.1).all()
    assert (data["jaw_n"][-tasks.HOLD_TICKS :, 0] < 0.05).all()
    assert data["effort"].shape == (st.steps, 12)

    # Counterfactuals that share the same final pose must fail.
    jaw = data["jaw_n"].copy()
    jaw[events["lift"] + 1, 0] = 0
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "lost_before_destination"
    jaw = data["jaw_n"].copy()
    jaw[events["carry"] + 1 :, 0] = 0
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "dropped_lid"
    jaw[events["carry"] + 1 :, 0] = 1
    assert st.score(dict(data, jaw_n=jaw))["failure"] == "not_released"
    slipped = data["position"].copy()
    slipped[-1, 0] -= st.arm.base.root[:3, 1] * 0.04
    assert st.score(dict(data, position=slipped))["failure"] == "lid_not_settled"
    q = data["q"].copy()
    q[-1] = q[events["release"]]
    assert st.score(dict(data, q=q))["failure"] == "not_withdrawn"

    if not st.drive:
        assert result["base_travel_m"] == 0
        np.testing.assert_array_equal(data["q"][:, :2], 0)
        return

    from roboassets.robots import drive

    from roboscenario.scene_trials import replay_motion
    from roboscenario.sensor_rig import SceneRig
    from roboscenario.sensor_sources import KitchenArm

    replayed = trials.execute(st, efforts=data["effort"])
    for key in data:
        np.testing.assert_array_equal(replayed[key], data[key])
    assert 0.16 < result["base_travel_m"] < 0.21
    assert st.drive.travel(data["q"][events["grasp"]]) == pytest.approx(st.approach_m, abs=0.003)
    q = data["q"].copy()
    q[events["grasp"] :, :2] = q[events["grasp"], :2]
    assert st.score(dict(data, q=q))["failure"] == "incomplete_drive"
    source = KitchenArm(st, data)
    scene = SceneRig(source, dict(select=["onboard", "wrist"], room_camera=False))
    camera, _ = scene.pose(st.steps, None)
    motion = replay_motion(source, st.steps, stride=st.steps)
    expected = drive(st.arm.base, *data["q"][-1, :2]).root
    np.testing.assert_allclose(np.reshape(motion["mobile_panda.base"][-1], (3, 4)), expected[:3])
    source.drive = None
    parked, _ = scene.pose(st.steps, None)
    for view in ("onboard", "wrist"):
        np.testing.assert_allclose(
            camera[view][:3, 3] - parked[view][:3, 3],
            expected[:3, 3] - st.arm.base.root[:3, 3],
            atol=1e-8,
        )


@pytest.mark.parametrize("seed,side", [(2105, "left"), (2106, "right"), (2111, "right")])
def test_lid_on_empty_counter(seed, side):
    st = build_station(seed, **tasks.resolve("place_lid_on_counter", "pot_lid", seed))
    assert st.receiver.asset.name == "cabinet" and st.support == "oven"
    assert st.placement_side == side and st.margin >= 0.015
    assert st.torso_locked and not st.drive
    assert not any(p.name == "destination" for p in st.places)
    cap = next(p for p in st.receiver.asset.parts if p.name == "cap")
    local = (st.landing - st.receiver.center) @ st.receiver.root[:3, :3] - cap.center
    assert local[2] == pytest.approx(cap.half[2])
    assert np.min(cap.half[:2] - abs(local[:2])) >= st.spec.radius + 0.015
    data = trials.execute(st)
    result = st.score(data)
    assert result["passed"], result
    assert result["placement_error_m"] < 0.002
    assert result["events"]["carry"] < result["events"]["release"] < result["events"]["goal"]
    assert (data["support_n"][-tasks.HOLD_TICKS :, 0] > 0.1).all()
    assert (data["jaw_n"][-tasks.HOLD_TICKS :, 0] < 0.05).all()
    np.testing.assert_array_equal(data["effort"][:, :3], 0)
    np.testing.assert_allclose(np.ptp(data["q"][:, :3], axis=0), 0, atol=1e-8)


def test_blocked_counter_is_not_cleared_for_lid():
    from roboscenario.kitchen.layout import NoWorktopError

    with pytest.raises(NoWorktopError, match="empty counter"):
        build_station(2100, **tasks.resolve("place_lid_on_counter", "pot_lid", 2100))


def test_narrow_counter_uses_smaller_cookware():
    st = build_station(1909, **tasks.resolve("place_lid", "pot_lid", 1909))
    assert "saucepan" in st.instruction
    assert st.pot.asset.movable and st.placement_side == "right"


def test_mobile_placement_stays_clear_of_overhead_cabinet():
    st = build_station(1910, **tasks.resolve("place_lid", "pot_lid", 1910))
    assert st.drive and st.placement_side == "left"
    assert any(p.name == "wall_" + st.support for p in st.places)
    result = st.score(trials.execute(st))
    assert result["passed"], result
    assert 0.11 < result["base_travel_m"] < 0.15
    assert result["placement_error_m"] < 0.003


def test_replace_lid_requires_release_on_rim():
    st = build_station(2216, **tasks.resolve("replace_lid", "pot_lid", 2216))
    data = trials.execute(st)
    result = st.score(data)
    assert result["passed"] and result["rim_error_m"] < 0.004
    assert result["torso_locked"] and not np.any(data["effort"][:, :3])
    assert result["events"]["carry"] < result["events"]["release"] < result["events"]["goal"]
    missed = data["position"].copy()
    missed[-1, 0, 0] += 0.01
    assert not st.score(dict(data, position=missed))["passed"]


def test_uncover_to_trivet_uses_arm_and_three_measured_goals():
    seed = 3005
    station = build_station(seed, **tasks.resolve("uncover_to_trivet", "pot_lid", seed))
    assert station.receiver.asset.name == "heat_trivet"
    assert station.counter_name.startswith("cabinet")
    data = trials.execute(station)
    outcome = station.score(data)
    assert outcome["passed"], outcome
    assert outcome["action_mode"] == "arm_only"
    lift, carry, placed = outcome["step_ticks"]
    assert 0 < lift < carry < placed < station.steps
    assert outcome["events"]["release"] < placed
    assert outcome["counter_clearance_m"] >= 0.015
    held = data["jaw_n"].copy()
    held[lift:carry] = 0
    assert not station.score(dict(data, jaw_n=held))["passed"]
