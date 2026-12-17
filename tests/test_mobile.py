from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")
import roboassets as ra
from roboassets.robot_rooms import APPROACHES
from roboassets.robots import dock_robot, wheel_angles

from roboscenario.asset_room import from_environment, from_placements
from roboscenario.mobile import GOALS, Lane, lanes


@pytest.mark.parametrize("room", APPROACHES)
@pytest.mark.parametrize("yaw", [0, 0.37])
def test_three_goals_share_an_unchanged_start_and_reject_the_other_controllers(room, yaw):
    scene = from_environment(room, center=(1, 2, 0), yaw=yaw)
    routes = tuple(lanes(scene))
    assert len(routes) == len(APPROACHES[room])
    for lane in routes:
        start = lane.robot.center
        for goal in GOALS:
            controls = lane.script(goal)
            for instruction in GOALS:
                trial = lane.execute(instruction, controls)
                assert trial["passed"] == (instruction == goal)
                assert trial["centers_m"][0] == list(start)
            result = lane.execute(goal, controls)
            assert result["failure"] is None
            assert result["error_m"] < 1e-9
            gap = {"dock": 0, "wait": 0.1, "hold": lane.distance_m}[goal]
            final = dock_robot(lane.robot, lane.dock, gap=gap)
            assert result["centers_m"][-1] == pytest.approx(final.center)
            assert result["terminal_gaps_m"] == pytest.approx({"positive": gap, "negative": gap})
            assert lane.robot.center == start


@pytest.fixture
def vacuum():
    return next(lanes(from_environment("vacuum_apartment")))


def test_checked_path_includes_intermediate_excursions(vacuum):
    def run(goal, *moves):
        return vacuum.execute(goal, [wheel_angles(vacuum.robot.asset, -d) for d in moves])

    d = vacuum.distance_m
    assert run("dock", d - 0.001)["passed"]
    assert run("dock", d - 0.003)["failure"] == "missed_target"
    assert run("dock", d + 0.001, -0.001)["failure"] == "outside_lane"
    assert run("dock", -0.1, d + 0.1)["failure"] == "outside_lane"
    assert run("wait", d, -0.1)["failure"] == "overshot_wait"
    assert run("hold", 0.01, -0.01)["failure"] == "moved"


def test_blocker_between_endpoints_rejects_the_lane(vacuum):
    obstacle = ra.Place("obstacle", ra.load("cup"), (1.64, 0.4, 0))
    changed = from_placements(vacuum.room.name, (*vacuum.room.places, obstacle))
    with pytest.raises(ValueError, match="Blocked.*obstacle"):
        next(lanes(changed))


@pytest.mark.parametrize("change", ["already_docked", "lateral", "rotated", "off_floor"])
def test_bad_starts_are_invalid_instead_of_failed_trials(vacuum, change):
    robot = vacuum.robot
    bad = {
        "already_docked": dock_robot(robot, vacuum.dock),
        "lateral": replace(robot, center=(1.7, -0.684, 0)),
        "rotated": replace(robot, yaw=0.1),
        "off_floor": replace(robot, center=(1.64, -3, 0)),
    }[change]
    changed = [bad if p is robot else p for p in vacuum.room.places]
    with pytest.raises(ValueError, match="aligned|floor"):
        next(lanes(from_placements(vacuum.room.name, changed)))


def test_cargo_must_rest_on_the_carrier():
    room = from_environment("robot_cafe")
    above = [
        replace(p, center=(-0.152, -0.652, 0.89)) if p.name == "cup" else p for p in room.places
    ]
    with pytest.raises(ValueError, match="unsupported"):
        next(lanes(from_placements(room.name, above)))


@pytest.mark.parametrize(
    "bad", [[], [1, 2], [[1, 2]], [[np.nan, np.nan]], [[True, True]], [["1", "1"]]]
)
def test_invalid_wheel_input_is_an_error(vacuum, bad):
    with pytest.raises(ValueError, match="wheel"):
        vacuum.execute("hold", bad)


def test_mismatched_robot_and_dock(vacuum):
    with pytest.raises(ValueError, match="distinct"):
        Lane(vacuum.room, vacuum.robot, vacuum.robot)
    with pytest.raises(ValueError, match="Unknown goal"):
        vacuum.execute("open", [[0, 0]])
    with pytest.raises(ValueError, match="steps"):
        vacuum.script("hold", steps=0)
