import numpy as np

from roboscenario.capillary_surface_energy import energy_and_forces


def test_surface_force_is_energy_gradient_and_conserves_momentum():
    points = np.random.default_rng(12).uniform(-.003,.003,(24,3))
    volume = np.full(24,1e-9)
    options = dict(support_radius_m=.004,surface_tension_n_m=.0728)
    energy, forces = energy_and_forces(points,volume,**options)
    assert energy > 0
    np.testing.assert_allclose(forces.sum(0),0,atol=1e-16)
    for i,axis in [(0,0),(7,2),(15,1)]:
        delta = np.zeros_like(points)
        delta[i,axis] = 1e-8
        plus,_ = energy_and_forces(points+delta,volume,**options)
        minus,_ = energy_and_forces(points-delta,volume,**options)
        np.testing.assert_allclose(forces[i,axis],-(plus-minus)/2e-8,rtol=2e-7)


def test_surface_energy_scales_as_area_and_force_as_length():
    points = np.random.default_rng(18).uniform(-.003,.003,(24,3))
    volume = np.full(24,1e-9)
    energy, forces = energy_and_forces(points,volume,support_radius_m=.004,surface_tension_n_m=.0728)
    doubled, larger = energy_and_forces(2*points,8*volume,support_radius_m=.008,surface_tension_n_m=.0728)
    np.testing.assert_allclose(doubled,4*energy,rtol=1e-12)
    np.testing.assert_allclose(larger,2*forces,atol=1e-16)
