import numpy as np
from scipy.integrate import trapezoid

from roboscenario.capillary_cohesion import PLANAR_KERNEL_MOMENT, energy_and_forces


def test_planar_interface_normalization_is_the_kernel_first_moment():
    # Independent numerical radial integration of the normalized 3D kernel.
    q = np.linspace(0, 1, 10001)
    kernel = np.where(q <= 0.5, 1 - 6*q*q + 6*q**3, 2*(1-q)**3)
    assert abs(8 * trapezoid(q**3 * kernel, q) - PLANAR_KERNEL_MOMENT) < 1e-10


def test_pair_forces_are_energy_gradient_and_conserve_momentum_and_torque():
    rng = np.random.default_rng(37)
    p = rng.uniform(-0.002, 0.002, (12, 3))
    v = rng.uniform(0.6e-9, 1.2e-9, len(p))
    properties = dict(support_radius_m=0.003, surface_tension_n_m=0.0728)
    energy, force = energy_and_forces(p, v, **properties)
    assert np.isfinite(energy)
    np.testing.assert_allclose(force.sum(0), 0, atol=1e-17)
    np.testing.assert_allclose(np.cross(p, force).sum(0), 0, atol=1e-20)
    epsilon = 1e-8
    gradient = np.zeros_like(p)
    for index in np.ndindex(p.shape):
        plus, minus = p.copy(), p.copy()
        plus[index] += epsilon
        minus[index] -= epsilon
        gradient[index] = (
            energy_and_forces(plus, v, **properties)[0]
            - energy_and_forces(minus, v, **properties)[0]
        ) / (2 * epsilon)
    np.testing.assert_allclose(force, -gradient, rtol=1e-6, atol=1e-12)
