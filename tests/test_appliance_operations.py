"""Appliance demonstrations require physical contact and measured effects."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.appliance_jobs import HANDLING, OPERATIONS
from roboscenario.kitchen.cameras import covered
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


@pytest.mark.parametrize("action", [*OPERATIONS, *HANDLING])
def test_measured_appliance_operation(action):
    seed = {"load_oven": 3601, "organize_refrigerator": 2700}.get(action, 3402)
    row = tasks.shuffle(seed, action)
    station = build_station(seed, **tasks.resolve(action, row["object"], seed))
    data = trials.execute(station)
    result = station.score(data)
    assert result["passed"], result
    assert len(result["step_ticks"]) == len(tasks.task_steps(action))
    assert np.all(np.diff(result["step_ticks"]) > 0)
    assert not station.score(dict(data, jaw_n=np.zeros_like(data["jaw_n"])))["passed"]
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
    frames[7]["sensors"]["wrist"]["visible_pixels"][cup] = 0
    assert not covered(trial, key, (key, cup))
