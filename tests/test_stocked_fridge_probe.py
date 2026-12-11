from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.stocked_fridge_probe import hinge_handle_frame, opposing_contacts


@pytest.mark.parametrize("direction", [-1, 1])
def test_opening_tangent_follows_signed_native_hinge(direction):
    radial, tangent = hinge_handle_frame(
        np.array([0.0, 0.0, 1.0]),
        np.array([1.0, 2.0, 3.0]),
        np.array([0.3, 2.0, 3.4]),
        direction,
    )
    np.testing.assert_allclose(radial, [-1, 0, 0])
    np.testing.assert_allclose(tangent, [0, -direction, 0])


def test_handle_contact_requires_two_distinct_pads_on_selected_handle():
    def contacts(*pairs):
        return [SimpleNamespace(geom1=a, geom2=b) for a, b in pairs]

    pads = [{3, 4}, {8}]
    assert opposing_contacts(contacts((3, 17), (17, 4), (8, 18)), pads, 17) == [True, False]
    assert opposing_contacts(contacts((3, 17), (17, 8)), pads, 17) == [True, True]
    assert opposing_contacts(contacts((3, 8), (17, 9)), pads, 17) == [False, False]
