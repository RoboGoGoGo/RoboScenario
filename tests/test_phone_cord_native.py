"""Mass and angular inertia must include clamped rod vertices."""

from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario.phone_cord_native import merge_pinned_mass


def test_pinned_mass_preserves_origin_inertia_and_first_moment():
    inertial = ET.fromstring(
        '<inertial mass=".14" pos="0 0 .008" diaginertia=".00024 .000057 .000296"/>'
    )
    points = np.array([[0, -0.09, 0.008], [0.00625, -0.09, 0.008]])
    node_mass = 0.000069
    merge_pinned_mass(inertial, points, node_mass)
    mass = float(inertial.get("mass"))
    center = np.fromstring(inertial.get("pos"), sep=" ")
    xx, yy, zz, xy, xz, yz = np.fromstring(inertial.get("fullinertia"), sep=" ")
    tensor = np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]])
    original = np.array([0, 0, 0.008])

    def shift(point):
        return (point @ point) * np.eye(3) - np.outer(point, point)

    assert mass == pytest.approx(0.14 + 2 * node_mass, abs=1e-15)
    np.testing.assert_allclose(mass * center, 0.14 * original + node_mass * points.sum(0))
    expected = np.diag([0.00024, 0.000057, 0.000296]) + 0.14 * shift(original)
    expected += node_mass * sum(shift(p) for p in points)
    np.testing.assert_allclose(tensor + mass * shift(center), expected, atol=1e-15)
    assert np.linalg.eigvalsh(tensor).min() > 0


def test_unsupported_inertia_frame_is_rejected():
    inertial = ET.fromstring(
        '<inertial mass=".14" pos="0 0 .008" quat=".7071 0 0 .7071" diaginertia="1 1 1"/>'
    )
    with pytest.raises(ValueError, match="body-aligned"):
        merge_pinned_mass(inertial, [[0, 0, 0]], 0.001)
