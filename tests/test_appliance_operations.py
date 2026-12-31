"""Appliance demonstrations require physical contact and measured effects."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.appliance_jobs import HANDLING, OPERATIONS
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.goals import step_metadata
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("action", [*OPERATIONS, *HANDLING])
def test_appliance_catalog(action):
    job = (OPERATIONS | HANDLING)[action]
    assert tasks.task_steps(action) == job.steps
    row = tasks.shuffle(3402, action)
    assert row["object"] == job.target
    assert tasks.resolve(action, job.target, 3402)["transfer"] == action


def test_each_control_must_be_visible_on_approach():
    keys = ["washer.quick", "washer.start"]
    frames = [
        dict(tick=t, sensors={"wrist": dict(visible_pixels=dict.fromkeys(keys, 12))})
        for t in (0, 100, 425, 900)
    ]
    trial = dict(
        outcome=dict(passed=True, controls=keys, step_ticks=[160, 910, 970]), frames=frames
    )
    assert covered(trial, keys[0], keys)
    frames[-1]["sensors"]["wrist"]["visible_pixels"][keys[1]] = 0
    assert not covered(trial, keys[0], keys)


@pytest.mark.parametrize("action", ["make_coffee", "brew_espresso"])
@pytest.mark.parametrize("seed, blocked", [(3402, False), (3406, True)])
def test_espresso_parking_follows_the_actual_reach(action, seed, blocked):
    import roboassets as ra

    from roboscenario.kitchen.controls import countertop_bays
    from roboscenario.kitchen.layout import NoWorktopError, _fits
    from roboscenario.kitchen.transfers import _park

    row = tasks.shuffle(seed, action)
    station = build_station(seed, **tasks.resolve(action, row["object"], seed))
    unit, switch = station.component
    room = ra.cooking_setup(ra.kitchen(**row["design"]["recipe"]).places)
    original, first = next(countertop_bays(room, "espresso_machine"))
    offset = (
        (-0.325, -0.75)
        if action == "make_coffee"
        else (switch.handle[0] - 0.21, switch.handle[1] - 0.61)
    )
    if blocked:
        with pytest.raises(NoWorktopError):
            _park({p.name: p for p in original}, first, offset)
        assert not np.allclose(unit.root, first.root)
    else:
        np.testing.assert_array_equal(unit.root, first.root)
    base = station.arm.base
    local = np.linalg.inv(unit.root) @ [*base.center, 1]
    np.testing.assert_allclose(local[:2], offset)
    assert _fits(base, station.places)
    if action == "make_coffee":
        top = next(p for p in station.places if p.name == station.pickup_support)
        assert top.bounds[1, 2] == pytest.approx(station.landing[2])
        assert np.all(top.bounds[0, :2] < station.landing[:2] - 0.04)
        assert np.all(top.bounds[1, :2] > station.landing[:2] + 0.04)


def test_press_the_far_program_key_after_loading_from_the_right():
    seed, action = 3404, "load_and_start_dishwasher"
    row = tasks.shuffle(seed, action)
    station = build_station(seed, **tasks.resolve(action, row["object"], seed))
    unit, _ = station.component
    # Keep this a test of the right-hand stand even if the sampler changes.
    local = np.linalg.inv(unit.root) @ [*station.plate.center, 1]
    assert local[0] > 0 and station.links[0].handle[0] < 0
    data = trials.execute(station)
    result = station.score(data)
    assert result["passed"], result
    assert result["effects"]["program"] == "Quick"
    assert result["effects"]["spray_angle_rad"] > 0.1
    assert station._presses(data) == result["step_ticks"][-3:-1]
    assert data["contact_n"].max() < 0.1
    for column in (-2, -1):
        pads = data["jaw_n"][:, column]
        assert pads.max() > 0.1 and pads[-20:].max() < 0.1


@pytest.mark.parametrize("action", [*OPERATIONS, *HANDLING])
def test_measured_appliance_operation(action):
    seed = {
        "load_oven": 3601,
        "organize_refrigerator": 2700,
        "heat_breakfast": 3501,
        "load_and_start_dishwasher": 3401,
        "wash_dinner_plate": 3401,
    }.get(action, 3402)
    row = tasks.shuffle(seed, action)
    station = build_station(seed, **tasks.resolve(action, row["object"], seed))
    data = trials.execute(station)
    result = station.score(data)
    assert result["passed"], result
    assert len(result["step_ticks"]) == len(tasks.task_steps(action))
    assert np.all(np.diff(result["step_ticks"]) > 0)
    assert not station.score(dict(data, jaw_n=np.zeros_like(data["jaw_n"])))["passed"]
    if action in ("heat_breakfast", "load_and_start_dishwasher", "wash_dinner_plate"):
        ticks = result["step_ticks"]
        assert station.bodies == (result["loaded_payload"],)
        assert set(result["step_targets"]) == set(station.items)
        assert len(result["step_targets"]) == len(ticks)
        assert result["placement_error_m"] < 0.025
        if action == "heat_breakfast":
            assert station.destination == result["destination"] == "counter"
            assert np.allclose(station.landing, station.bowl.center)
            assert ticks[7] - ticks[6] == 7500
            assert result["effects"]["heating_s"] == 30
            assert result["effects"]["temperature_c"] > 20
            missing = data["jaw_n"].copy()
            missing[ticks[7] :, 1] = 0
            assert not station.score(dict(data, jaw_n=missing))["passed"]
        else:
            assert result["effects"]["program"] == "Quick"
            assert result["effects"]["spray_angle_rad"] > 0.1
        assert not station.score(dict(data, other_drawers=np.zeros_like(data["other_drawers"])))[
            "passed"
        ]
        # An opened door or a displaced dish during operation invalidates the rollout.
        start = ticks[6 if action == "heat_breakfast" else 8]
        if action == "wash_dinner_plate":
            assert ticks[-1] - start == 7500
            assert result["effects"]["cycle_s"] == 30
            assert result["effects"]["washed"] == pytest.approx(1)
            assert result["effects"]["rinsed"] == pytest.approx(1)
            assert result["effects"]["wet"] == pytest.approx(0)
            assert result["effects"]["final_current_a"] == 0
            for key in ("travel", "other_drawers"):
                interrupted = data[key].copy()
                if key == "travel":
                    interrupted[ticks[10] + 1] = 0.025
                else:
                    interrupted[ticks[11] + 1, 0] = 0.004
                assert not station.score({**data, key: interrupted})["passed"]
            assert not station.score({k: v[: ticks[-1] - 1] for k, v in data.items()})["passed"]
        door = data["travel"].copy()
        door[start + 1] = 0.1
        assert not station.score(dict(data, travel=door))["passed"]
        pos = data["position"].copy()
        pos[start + 1, 0, 0] += 0.05
        assert not station.score(dict(data, position=pos))["passed"]
        other = [j for j in station.component[0].asset.joints if j != station.component[1]]
        repeated = data["other_drawers"].copy()
        key = station.links[0]
        repeated[1, other.index(key)] = key.travel
        assert not station.score(dict(data, other_drawers=repeated))["passed"]
        for channel in (-1, -2):
            missing = data["jaw_n"].copy()
            missing[:, channel] = 0
            assert not station.score(dict(data, jaw_n=missing))["passed"]
    if action == "make_coffee":
        assert station.bodies == (result["served_cup"],)
        assert result["effects"]["espresso_ml"] == pytest.approx(40, abs=0.1)
        assert result["placement_error_m"] < 0.02
        ticks = result["step_ticks"]
        for channel, interval in (
            (0, slice(None)),
            (1, slice(None, ticks[3])),
            (1, slice(ticks[5], None)),
        ):
            forces = data["jaw_n"].copy()
            forces[interval, channel] = 0
            assert not station.score(dict(data, jaw_n=forces))["passed"]
        assert not station.score(dict(data, travel=np.zeros_like(data["travel"])))["passed"]
        for key in ("support_n", "position"):
            altered = data[key].copy()
            if key == "position":
                altered[ticks[4], 0, 0] += 0.04
            else:
                altered[ticks[4], 0] = 0
            assert not station.score({**data, key: altered})["passed"]
        assert station.score(data) == result
        _, positions, _ = next(station.render_bodies(data))
        assert positions[0, 2] < 0
        assert np.linalg.norm(positions[-1, :2] - station.landing[:2]) < 0.02
        assert np.linalg.norm(positions[-1, :2] - positions[ticks[5], :2]) > 0.15
    if action == "load_oven":
        # When the empty gripper rises past the control panel, the camera
        # must stay outside the dial by at least the depth stream's near limit.
        oven = station.component[0]
        dial = next(p for p in oven.asset.parts if p.name == "dial_rear_right")
        camera = next(m for m in station.arm.base.asset.sensors if m.name == "wrist")
        frame = np.linalg.inv(oven.root) @ station.arm.base.root
        # Use the same joint-stop rounding as the sensor renderer.
        for q in np.clip(data["q"][::25], *station.arm.physics.limits.T):
            values = dict(zip(station.model.joint_names, q, strict=True))
            wrist = station.arm.rig.site_frames(values)["wrist"]
            eye = (frame @ wrist @ np.r_[camera.eye_m, 1])[:3]
            gap = np.maximum(np.abs(eye - dial.center) - dial.half, 0)
            assert np.linalg.norm(gap) >= 0.01
    if action in OPERATIONS:
        assert result["effects"]
        assert not station.score(dict(data, travel=np.zeros_like(data["travel"])))["passed"]
        if action in ("start_microwave", "start_dishwasher", "start_oven"):
            assert not station.score(
                dict(data, other_drawers=np.zeros_like(data["other_drawers"]))
            )["passed"]
        if action in ("fill_cup", "rinse_plate", "turn_off_faucet"):
            assert result["effects"]["final_flow_ml_s"] < 1e-6
        if action == "brew_espresso":
            assert result["effects"]["espresso_ml"] == pytest.approx(40, abs=0.1)


def test_tapered_cup_clearance_uses_both_radii():
    from roboscenario.kitchen.outcomes import _profile_height

    profile = [(0, -0.027), (0.018, -0.027), (0.028, 0.027), (0, 0.027)]
    vertical = np.array([0.0, 0.6, 0.8])
    low, high = _profile_height(profile, vertical)
    assert low == pytest.approx(-0.027 * 0.8 - 0.018 * 0.6)
    assert high == pytest.approx(0.027 * 0.8 + 0.028 * 0.6)
    assert _profile_height(profile, -vertical) == pytest.approx((-high, -low))


def test_coffee_requires_cup_and_switch_coverage_in_their_own_phases():
    key, cup = "machine.control", "cup"
    ticks = list(range(200, 2000, 200))
    frames = [
        dict(tick=t, sensors={"wrist": dict(visible_pixels={key: 10, cup: 20})})
        for t in [0, *ticks, 2000]
    ]
    trial = dict(
        outcome=dict(passed=True, controls=[key], served_cup=cup, step_ticks=ticks), frames=frames
    )
    assert covered(trial, key, (key, cup))
    frames[4]["sensors"]["wrist"]["visible_pixels"][key] = 0
    assert not covered(trial, key, (key, cup))
    frames[4]["sensors"]["wrist"]["visible_pixels"][key] = 10
    frames[5]["sensors"]["wrist"]["visible_pixels"][key] = 0
    assert not covered(trial, key, (key, cup))
    frames[5]["sensors"]["wrist"]["visible_pixels"][key] = 10
    frames[7]["sensors"]["wrist"]["visible_pixels"][cup] = 0
    assert not covered(trial, key, (key, cup))


def test_measured_coffee_goals_recover_the_original_cup_and_switch_without_rewriting():
    cup, key = "cup_a", "maker.switch"
    ticks = list(range(0, 900, 100))
    saved = dict(step_ticks=ticks, served_cup=cup, controls=[key])
    targets = [cup, cup, cup, key, key, cup, cup, cup, cup]
    goals = step_metadata(saved)
    assert goals == dict(step_targets=targets, step_ticks=ticks)
    assert "step_targets" not in saved
    assert step_metadata({**saved, **goals}) == goals
    for bad in (
        dict(step_ticks=ticks[:-1]),
        dict(step_targets=[cup] * 9),
        dict(controls=[key, key]),
        dict(controls=[cup]),
        dict(controls=[]),
    ):
        with pytest.raises(ValueError):
            step_metadata({**saved, **bad})


def test_loaded_appliance_camera_tracks_active_target():
    door, dish, first, second = items = ["oven.door", "dish", "oven.plus", "oven.go"]
    targets = [door, dish, door, first, second, door]
    ticks = [200 * (i + 1) for i in range(len(targets))]
    frames = [
        dict(tick=t, sensors={"wrist": dict(visible_pixels={name: 10})})
        for t, name in zip([0, *ticks], [dish, *targets], strict=True)
    ]
    trial = dict(
        outcome=dict(
            passed=True,
            controls=[first, second],
            loaded_payload=dish,
            step_targets=targets,
            step_ticks=ticks,
        ),
        frames=frames,
    )
    assert covered(trial, door, items)
    for i in range(len(frames)):
        assert not covered(dict(trial, frames=frames[:i] + frames[i + 1 :]), door, items)
