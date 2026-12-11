"""Private attractive/repulsive nonlocal surface energy in SI units.

With normalized cubic kernels W_h and W_(h/2), phi=W_(h/2)-W_h
has zero integral (zero continuum bulk virial pressure). Its missing-pair
planar-interface moment is C*h, C=31/560. E=sigma/(C*h) sum_ij Vi Vj phi_ij
therefore has planar surface energy sigma per area in the continuum limit.
The exact pair-energy gradient conserves momentum. This does not establish
discrete spatial convergence, physical water or a stable native solver.
"""

import math

import numpy as np
from scipy.spatial import cKDTree

PLANAR_MOMENT = 31/560


def kernel(radius, support):
    q = np.asarray(radius)/support
    norm = 8/(np.pi*support**3)
    value = np.where(q <= .5,1-6*q*q+6*q**3,2*(1-q)**3)
    slope = np.where(q <= .5,6*q*(3*q-2),-6*(1-q)**2)
    return np.where(q < 1,norm*value,0),np.where(q < 1,norm/support*slope,0)


def energy_and_forces(positions,volumes,*,support_radius_m,surface_tension_n_m):
    p,v = np.asarray(positions,dtype=float),np.asarray(volumes,dtype=float)
    h,sigma = support_radius_m,surface_tension_n_m
    if (p.ndim != 2 or p.shape[1] != 3 or v.shape != p.shape[:1]
        or not np.isfinite(p).all() or not np.isfinite(v).all() or not (v > 0).all()
        or not math.isfinite(h) or not math.isfinite(sigma) or h <= 0 or sigma < 0):
        raise ValueError("Declare finite SI particle geometry, positive volume and support")
    pairs = cKDTree(p).query_pairs(h,output_type="ndarray")
    forces = np.zeros_like(p)
    long_zero,_ = kernel(0,h)
    short_zero,_ = kernel(0,h/2)
    energy = float((v*v).sum()*(short_zero-long_zero))
    if len(pairs):
        i,j = pairs.T
        delta = p[i]-p[j]
        radius = np.linalg.norm(delta,axis=1)
        if (radius <= h*1e-10).any():
            raise ValueError("Coincident particles require separate qualification")
        long,slope_long = kernel(radius,h)
        short,slope_short = kernel(radius,h/2)
        energy += float(np.sum(2*v[i]*v[j]*(short-long)))
        pair = -2*sigma/(PLANAR_MOMENT*h)*(v[i]*v[j]*(slope_short-slope_long)/radius)[:,None]*delta
        np.add.at(forces,i,pair)
        np.add.at(forces,j,-pair)
    return sigma/(PLANAR_MOMENT*h)*energy,forces


def native_bikernel(scene,*,density_kg_m3,surface_tension_n_m):
    import importlib.metadata

    import genesis as gs
    import quadrants as qd
    from genesis.engine.solvers import sph_solver as native

    if importlib.metadata.version("genesis-world") != "1.5.0":
        raise ValueError("Use the pinned native SPH neighbor interface")
    if not all(math.isfinite(x) and x > 0 for x in (density_kg_m3,surface_tension_n_m)):
        raise ValueError("Declare positive finite SI capillary parameters")
    original = native.func_task_compute_non_pressure_forces
    coefficient = 2*surface_tension_n_m/(PLANAR_MOMENT*density_kg_m3)

    @qd.func
    def neighbor(i_p:int,j_p:int,i_b:int,ret:qd.template(),sph_state:native.SPHState,sph_info:native.SPHInfo):
        original(i_p,j_p,i_b,ret,sph_state,sph_info)
        delta = sph_state.particles_reordered.pos[i_p,i_b]-sph_state.particles_reordered.pos[j_p,i_b]
        h = sph_info.support_radius[None]
        long = native.func_cubic_kernel_derivative(delta,h,sph_info.kernel_norm[None],sph_info.kernel_dist_min[None])
        short = qd.Vector.zero(gs.qd_float,3)
        if delta.norm() < h*.5:
            short = native.func_cubic_kernel_derivative(delta,h*.5,sph_info.kernel_norm[None]*8,sph_info.kernel_dist_min[None])
        j_o = sph_state.hash_grid.particles_idx[j_p,i_b]
        volume = sph_info.particles.mass[j_o]/sph_info.particles.rho[j_o]
        ret.acc += gs.qd_float(coefficient)/h*volume*(long-short)

    class BiKernel:
        def bind(self):
            solver = scene.sim.sph_solver
            if scene.sim.rigid_solver.is_active or solver.sph_state.particles.pos.shape[1] != 1:
                raise ValueError("Qualify on one wall-free drop before room use")
            if solver.sph_info.particles.surface_tension.to_numpy().any():
                raise ValueError("Disable standard CSF for this private trial")
            np.testing.assert_allclose(solver.sph_info.particles.rho.to_numpy(),density_kg_m3,rtol=1e-6)

        def close(self):
            if native.func_task_compute_non_pressure_forces is not neighbor:
                raise RuntimeError("The private capillary neighbor binding changed")
            native.func_task_compute_non_pressure_forces = original

    native.func_task_compute_non_pressure_forces = neighbor
    return BiKernel()
