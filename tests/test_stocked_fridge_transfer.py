import numpy as np

from roboscenario.stocked_fridge_placement import inside_worktop
from roboscenario.stocked_fridge_transfer import full_clearance


def test_withdrawal_needs_the_back_of_the_object_to_clear_the_fridge():
    # A front-facing fridge rotated 90 degrees in the room.
    mouth = np.array([2.0, 1.0, 0.8])
    outward = np.array([1.0, 0.0, 0.0])
    corners = np.array([[1.98, 0.85, 1.0], [2.07, 0.85, 1.1], [2.07, 0.91, 1.0]])
    assert corners.mean(axis=0)[0] > mouth[0]
    np.testing.assert_allclose(full_clearance(corners, mouth, outward), -0.02)
    np.testing.assert_allclose(full_clearance(corners + 0.06 * outward, mouth, outward), 0.04)


def test_placement_requires_all_corners_inset_on_native_worktop():
    front_left = np.array([1.0, 2.0, 0.92])
    front_right = np.array([1.0, 3.0, 0.92])
    back_left = np.array([0.4, 2.0, 0.92])
    carton = np.array([[0.88, 2.05, 0.92], [0.94, 2.12, 1.0]])
    assert inside_worktop(carton, front_left, front_right, back_left)
    assert not inside_worktop(carton + [0.05, 0.0, 0.0], front_left, front_right, back_left)
    assert not inside_worktop(carton + [0.0, -0.07, 0.0], front_left, front_right, back_left)
