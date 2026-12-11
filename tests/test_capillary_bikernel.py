import numpy as np
from scipy.integrate import quad

from roboscenario.capillary_bikernel import PLANAR_MOMENT, energy_and_forces, kernel


def test_zero_bulk_pressure_and_planar_interface_normalization():
    # Integrals use dimensionless h=1; kernel breakpoints are explicit.
    def potential(r):
        return float(kernel(r,.5)[0]-kernel(r,1)[0])
    bulk = 4*np.pi*quad(lambda r:r*r*potential(r),0,1,points=[.25,.5])[0]
    planar = -np.pi*quad(lambda r:r**3*potential(r),0,1,points=[.25,.5])[0]
    assert abs(bulk) < 1e-12
    np.testing.assert_allclose(planar,PLANAR_MOMENT,rtol=1e-12)


def test_pair_forces_are_energy_gradient_and_conserve_momentum():
    points = np.random.default_rng(44).uniform(-.003,.003,(28,3))
    volume = np.full(28,1e-9)
    options = dict(support_radius_m=.004,surface_tension_n_m=.0728)
    _,force = energy_and_forces(points,volume,**options)
    np.testing.assert_allclose(force.sum(0),0,atol=1e-16)
    for i,axis in [(2,1),(9,0),(17,2)]:
        delta = np.zeros_like(points)
        delta[i,axis] = 1e-8
        plus,_ = energy_and_forces(points+delta,volume,**options)
        minus,_ = energy_and_forces(points-delta,volume,**options)
        np.testing.assert_allclose(force[i,axis],-(plus-minus)/2e-8,rtol=2e-7)
