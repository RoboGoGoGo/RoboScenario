"""Check evidence of layering and visibility of initially covered ingredients."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.counter_review import _check_meal
from roboscenario.kitchen.counter_service import _settled_layer


def test_load_can_briefly_jostle_a_layer_only_on_contact():
    force = np.ones((1300, 3))
    grip = np.zeros((1300, 3, 2))
    for i, t in enumerate((500, 900), 1):
        grip[t - 150 : t, i] = 1
        force[t - 150 : t, i] = 0
    data = dict(jaw_n=grip, support_n=force)
    speed = np.zeros(1300)
    level = np.ones(1300, dtype=bool)
    pos = np.zeros((1300, 3))

    def place():
        return _settled_layer(data, {1: 0, 2: 1}, 0, pos, level, speed, 100)

    speed[[501, 900]] = 0.02
    assert place() == 224
    speed[450] = 0.02
    assert place() is None
    speed[450] = 0
    level[501] = False
    assert place() is None
    level[501] = True
    pos[901, 0] = 0.006
    assert place() is None
    pos[901, 0] = 0
    speed[-1] = 0.02
    assert place() is None


def test_layers_must_be_centered_on_the_correct_base():
    local = np.array([[0, -0.073, 0.0], [0, -0.073, 0.033], [0, 0.073, 0.0], [0, 0.073, 0.033]])
    fixtures = {"plate_0": local[0], "plate_1": local[2]}
    _check_meal("hash_plates", local, fixtures)
    with pytest.raises(ValueError, match="off-center"):
        _check_meal("open_roll_plates", local[[0, 2, 3, 1]], fixtures)
    local[1, 2] = 0
    with pytest.raises(ValueError, match="Missing"):
        _check_meal("hash_plates", local, fixtures)


def test_cover_must_reveal_both_items_before_plating():
    names = ("lid", "rice", "dumpling")
    result = dict(
        passed=True,
        destination="unpacked_lunch",
        workpieces=names,
        step_ticks=[66, 99, 192, 210, 270, 310],
    )
    frames = []
    for t in range(0, 326, 25):
        counts = dict(lid=10, rice=10 if t >= 100 else 0, dumpling=10 if t >= 100 else 0)
        frames.append(dict(tick=t, sensors={"onboard": dict(visible_pixels=counts)}))
    trial = dict(frames=frames, outcome=result)
    assert covered(trial, "lid", names)
    frames[4]["sensors"]["onboard"]["visible_pixels"]["dumpling"] = 0
    assert not covered(trial, "lid", names)
    result["destination"] = "covered_lunch"
    assert not covered(trial, "lid", names)


def test_lid_has_to_end_on_rim():
    fixture = {"lunch_box": np.zeros(3)}
    local = np.array([[0, -0.042, 0.008], [0, 0.042, 0.008], [0, 0, 0.068]])
    _check_meal("covered_lunch", local, fixture)
    local[-1, 2] = 0.041
    with pytest.raises(ValueError, match="closed"):
        _check_meal("covered_lunch", local, fixture)


def test_tray_order_comes_from_positions_not_the_instruction():
    fixtures = {"taco_tray": np.zeros(3)}
    actual = np.array([[0, 0, 0.006], [0, -0.096, 0.006], [0, 0.096, 0.006]])
    _check_meal("taco_tray", actual, fixtures)
    with pytest.raises(ValueError, match="assigned"):
        _check_meal("taco_tray", actual[::-1], fixtures)


@pytest.mark.parametrize(("goal", "step"), [("ice_tub", 0.096), ("shared_fruit_bowl", 0.071)])
def test_tall_items_fill_near_to_far_to_clear_the_wrist_camera(goal, step):
    targets = np.array([[0, step, 0.006], [0, 0, 0.006], [0, -step, 0.006]])
    _check_meal(goal, targets, {goal: np.zeros(3)})
    with pytest.raises(ValueError, match="assigned"):
        _check_meal(goal, targets[::-1], {goal: np.zeros(3)})
