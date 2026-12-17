import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.asset_room import from_environment
from roboscenario.mobile import lanes
from roboscenario.tray import TrayExperiment


def test_braking_changes_payload_motion_at_the_same_dock_and_cruise_speed():
    trial = TrayExperiment(next(lanes(from_environment("robot_cafe"))))
    smooth = trial.execute("dock", trial.script("dock"))
    abrupt = trial.execute("dock", trial.script("dock", abrupt=True))
    assert smooth["alignment_passed"] and abrupt["alignment_passed"]
    assert smooth["passed"] and not abrupt["passed"]
    assert abrupt["failure"] == "unstable_payload"
    assert smooth["centers_m"][-1] == pytest.approx(abrupt["centers_m"][-1])
    a, b = smooth["payload"], abrupt["payload"]
    assert a["initial"] == b["initial"]
    assert a["peak_speed_m_s"] == pytest.approx(b["peak_speed_m_s"])
    assert b["peak_acceleration_m_s2"] > 10 * a["peak_acceleration_m_s2"]
    assert set(a["items"]) == {"cup", "cup_2", "berry_tart", "butter_waffle"}
    for name, item in a["items"].items():
        assert item["supported"]
        assert item["peak_shift_m"] < 0.001
        assert b["items"][name]["peak_shift_m"] > 0.03
        assert len(item["position_m"]) == len(smooth["centers_m"])
        assert len(item["support_impulse_z_ns"]) == len(smooth["wheel_radians"])
        # Each isolated item must be carried against gravity throughout the smooth trial.
        elapsed = len(smooth["wheel_radians"]) * a["dt_s"]
        assert sum(item["support_impulse_z_ns"]) == pytest.approx(
            item["mass_kg"] * 9.81 * elapsed, rel=1e-3
        )
    acceleration = np.array(a["base_acceleration_m_s2"])
    np.testing.assert_allclose(acceleration.sum(axis=0), 0, atol=1e-9)
    assert np.cumsum(acceleration[:, 1]).sum() * a["dt_s"] ** 2 == pytest.approx(
        trial.lane.distance_m
    )


@pytest.mark.parametrize("hz", [100, 200])
def test_script_timing_and_alignment_in_rotated_room(hz):
    lane = next(lanes(from_environment("robot_cafe", yaw=0.25)))
    trial = TrayExperiment(lane, hz=hz)
    for goal in ("dock", "wait", "hold"):
        commands = trial.script(goal)
        assert len(commands) == int(4.3 * hz)
        assert np.all(commands[-int(0.30 * hz) :] == 0)
        assert lane.execute(goal, commands)["passed"]
    with pytest.raises(ValueError, match="at rest"):
        trial.execute("dock", [[-0.1, -0.1]])


def test_empty_carrier_is_not_a_payload_trial():
    with pytest.raises(ValueError, match="cargo"):
        TrayExperiment(next(lanes(from_environment("vacuum_apartment"))))
