"""Private SI free-surface energy gradient; physical validation is separate.

E = 2 sigma sum_i V_i (sqrt(|n_i|² + epsilon²) - epsilon),
n_i = sum_j V_j grad W(x_i-x_j), with fixed rest volumes V_i=m_i/rho0.
Differentiating this same discrete energy gives pair forces
F_i = -2 sigma V_i sum_j V_j Hess(W_ij) (u_i-u_j),
u_i = n_i/sqrt(|n_i|²+epsilon²). Equal opposite pairs conserve momentum.
The factor two accounts for integrating only inside the fluid: a symmetric
kernel's smoothed indicator falls from one to one half at a planar boundary.
This avoids independently estimating curvature from normalized noisy normals.
"""

import math

import numpy as np
from scipy.spatial import cKDTree


def energy_and_forces(positions, volumes, *, support_radius_m, surface_tension_n_m,
    normal_regularization=.01):
    p, v = np.asarray(positions, dtype=float), np.asarray(volumes, dtype=float)
    h, sigma = support_radius_m, surface_tension_n_m
    if (p.ndim != 2 or p.shape[1] != 3 or v.shape != p.shape[:1]
        or not np.isfinite(p).all() or not np.isfinite(v).all() or not (v > 0).all()
        or not all(math.isfinite(x) for x in (h,sigma,normal_regularization))
        or h <= 0 or sigma < 0 or normal_regularization <= 0):
        raise ValueError("Declare finite SI positions, positive rest volumes and support")
    pairs = cKDTree(p).query_pairs(h, output_type="ndarray")
    normals, forces = np.zeros_like(p), np.zeros_like(p)
    if len(pairs):
        i, j = pairs.T
        offset = p[i]-p[j]
        radius = np.linalg.norm(offset, axis=1)
        if (radius <= h*1e-10).any():
            raise ValueError("Coincident particles need a separately qualified regularization")
        unit, q = offset/radius[:,None], radius/h
        norm = 8/(np.pi*h**3)
        slope = norm/h*np.where(q <= .5, 6*q*(3*q-2), -6*(1-q)**2)
        second = norm/h**2*np.where(q <= .5, 36*q-12, 12*(1-q))
        gradient = slope[:,None]*unit
        np.add.at(normals,i,v[j,None]*gradient)
        np.add.at(normals,j,-v[i,None]*gradient)
    length = np.sqrt(np.einsum("ij,ij->i",normals,normals)+(normal_regularization/h)**2)
    energy = 2*sigma*float(np.sum(v*(length-normal_regularization/h)))
    if len(pairs):
        difference = normals[i]/length[i,None]-normals[j]/length[j,None]
        tangential = slope/radius
        hessian = tangential[:,None]*difference+(second-tangential)[:,None]*np.einsum("ij,ij->i",difference,unit)[:,None]*unit
        pair = -2*sigma*v[i,None]*v[j,None]*hessian
        np.add.at(forces,i,pair)
        np.add.at(forces,j,-pair)
    return energy, forces


def native_surface_energy(scene, *, density_kg_m3, surface_tension_n_m):
    """Process-local neighbor-force candidate; never modify installed sources."""
    import importlib.metadata

    import genesis as gs
    import quadrants as qd
    from genesis.engine.solvers import sph_solver as native

    if importlib.metadata.version("genesis-world") != "1.5.0":
        raise ValueError("Use the pinned native SPH neighbor interface")
    if not all(math.isfinite(x) and x > 0 for x in (density_kg_m3,surface_tension_n_m)):
        raise ValueError("Declare finite positive SI surface tension and density")
    original = native.func_task_compute_non_pressure_forces
    coefficient = 2*surface_tension_n_m/density_kg_m3

    @qd.func
    def energy_neighbor(i_p:int,j_p:int,i_b:int,ret:qd.template(),
        sph_state:native.SPHState,sph_info:native.SPHInfo):
        original(i_p,j_p,i_b,ret,sph_state,sph_info)
        offset = sph_state.particles_reordered.pos[i_p,i_b]-sph_state.particles_reordered.pos[j_p,i_b]
        radius = offset.norm()
        h = sph_info.support_radius[None]
        if radius > sph_info.kernel_dist_min[None]:
            axis = offset/radius
            q = radius/h
            slope = -6.0*(1.0-q)**2
            second = 12.0*(1.0-q)
            if q <= .5:
                slope = 6.0*q*(3.0*q-2.0)
                second = 36.0*q-12.0
            slope *= sph_info.kernel_norm[None]/h
            second *= sph_info.kernel_norm[None]/(h*h)
            ni = sph_state.particles_normal_reordered[i_p,i_b]
            nj = sph_state.particles_normal_reordered[j_p,i_b]
            epsilon = .01/h
            difference = ni/qd.sqrt(ni.dot(ni)+epsilon*epsilon)-nj/qd.sqrt(nj.dot(nj)+epsilon*epsilon)
            hessian = slope/radius*difference+(second-slope/radius)*difference.dot(axis)*axis
            j_o = sph_state.hash_grid.particles_idx[j_p,i_b]
            volume = sph_info.particles.mass[j_o]/sph_info.particles.rho[j_o]
            ret.acc -= gs.qd_float(coefficient)*volume*hessian

    class SurfaceEnergy:
        def bind(self):
            solver = scene.sim.sph_solver
            if scene.sim.rigid_solver.is_active or solver.sph_state.particles.pos.shape[1] != 1:
                raise ValueError("Qualify this candidate on one wall-free drop first")
            if solver.sph_info.particles.surface_tension.to_numpy().any():
                raise ValueError("Disable standard CSF for the energy-gradient trial")
            np.testing.assert_allclose(solver.sph_info.particles.rho.to_numpy(),density_kg_m3,rtol=1e-6)

        def close(self):
            if native.func_task_compute_non_pressure_forces is not energy_neighbor:
                raise RuntimeError("The private capillary neighbor binding changed")
            native.func_task_compute_non_pressure_forces = original

    native.func_task_compute_non_pressure_forces = energy_neighbor
    return SurfaceEnergy()
