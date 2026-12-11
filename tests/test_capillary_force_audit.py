"""Independent force-audit invariance and SI scaling checks."""

import numpy as np

from roboscenario.capillary_force_audit import initial_surface_force


def parameters(scale=1):
    h = .002*scale
    return dict(rest_density=998.2, volume=(.001*scale)**3,
                support_radius=h, kernel_norm=8/(np.pi*h**3),
                minimum_distance=1e-5*scale, minimum_normal=0, tension=.0728)


def test_isolated_pair_equal_opposite_and_cubic_density():
    points = np.array([[-.0005, 0, 0], [.0005, 0, 0]])
    result = initial_surface_force(points, np.full(2, 998.2e-9), **parameters())
    expected_density = 998.2*1e-9*8/(np.pi*.002**3)*(1+.25)
    np.testing.assert_allclose(result["density"], expected_density)
    np.testing.assert_allclose(result["acceleration"][0], -result["acceleration"][1])
    assert result["acceleration"][0, 0] > 0


def test_translation_permutation_and_physical_length_scaling():
    points = np.random.default_rng(37).normal(size=(37, 3))*.001
    masses = np.full(len(points), 998.2e-9)
    original = initial_surface_force(points, masses, **parameters())
    order = np.random.default_rng(38).permutation(len(points))
    shifted = initial_surface_force(points[order]+[.2, -.1, .3], masses[order], **parameters())
    for field in ("density", "normal", "curvature", "acceleration"):
        np.testing.assert_allclose(shifted[field], original[field][order], rtol=1e-8, atol=1e-8)
    scale = 3
    scaled = initial_surface_force(points*scale, masses*scale**3, **parameters(scale))
    np.testing.assert_allclose(scaled["density"], original["density"])
    np.testing.assert_allclose(scaled["normal"], original["normal"]/scale)
    np.testing.assert_allclose(scaled["curvature"], original["curvature"]/scale)
    np.testing.assert_allclose(scaled["acceleration"], original["acceleration"]/scale**2)
