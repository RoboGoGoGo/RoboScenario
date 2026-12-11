"""Private conservative kernel cohesion candidate, not calibrated water.

Use the cubic SPH kernel W with support h and fixed particle volume V=m/rho0.
The free-surface energy is E = sigma/(C*h) sum_i V_i (1-sum_j V_j W_ij).
For a continuum planar interface C = pi/h integral_0^h r^3 W(r) dr = 31/280.
Its pair force is the negative energy gradient, 2*sigma/(C*h) V_i V_j grad W_ij.
This approximation needs independent drop and spatial-convergence checks.
It supplies forces, without particle position/velocity corrections or walls.
"""

import math

import numpy as np
from scipy.spatial import cKDTree

PLANAR_KERNEL_MOMENT = 31 / 280


def energy_and_forces(positions, volumes, *, support_radius_m, surface_tension_n_m):
    """Independent CPU reference for energy-gradient and conservation checks."""
    p, v = np.asarray(positions, dtype=float), np.asarray(volumes, dtype=float)
    h, sigma = support_radius_m, surface_tension_n_m
    if (
        p.ndim != 2 or p.shape[1] != 3 or v.shape != p.shape[:1]
        or not np.isfinite(p).all() or not np.isfinite(v).all() or not (v > 0).all()
        or not math.isfinite(h) or h <= 0 or not math.isfinite(sigma) or sigma < 0
    ):
        raise ValueError("Use finite particle geometry and positive SI volume/support")
    pairs = cKDTree(p).query_pairs(h, output_type="ndarray")
    kernel_norm = 8 / (np.pi * h**3)
    energy = float(v.sum() - kernel_norm * (v**2).sum())
    forces = np.zeros_like(p)
    if len(pairs):
        i, j = pairs.T
        offset = p[i] - p[j]
        distance = np.linalg.norm(offset, axis=1)
        q = distance / h
        value = np.where(q <= 0.5, 1 - 6 * q**2 + 6 * q**3, 2 * (1 - q)**3)
        derivative = np.where(q <= 0.5, 6 * q * (3 * q - 2), -6 * (1 - q)**2)
        energy -= float((2 * v[i] * v[j] * kernel_norm * value).sum())
        gradient = (
            kernel_norm / h * derivative / np.maximum(distance, 1e-30)
        )[:, None] * offset
        pair_force = (
            2 * sigma / (PLANAR_KERNEL_MOMENT * h) * v[i] * v[j]
        )[:, None] * gradient
        np.add.at(forces, i, pair_force)
        np.add.at(forces, j, -pair_force)
    return sigma / (PLANAR_KERNEL_MOMENT * h) * energy, forces


def native_free_drop_cohesion(scene, *, density_kg_m3, surface_tension_n_m):
    """Private process-local native neighbor-force extension for one free drop.

    The pinned force-field API cannot access neighbor tensors through captured
    arrays. Replace only the native neighbor task in this diagnostic process,
    before kernel compilation; no installed source or live worker is edited.
    The original task still supplies viscosity. Standard CSF must be zero.
    Return an object with bind() validation and close() restoration.
    """
    import importlib.metadata

    import genesis as gs
    import quadrants as qd
    from genesis.engine.solvers import sph_solver as native

    if not all(math.isfinite(x) and x > 0 for x in (density_kg_m3, surface_tension_n_m)):
        raise ValueError("Declare positive finite SI capillary parameters")
    if importlib.metadata.version("genesis-world") != "1.5.0":
        raise ValueError("Use the pinned native neighbor-task interface")
    original = native.func_task_compute_non_pressure_forces
    coefficient = 2 * surface_tension_n_m / (PLANAR_KERNEL_MOMENT * density_kg_m3)

    @qd.func
    def cohesive_neighbor(
        i_p: int, j_p: int, i_b: int, ret: qd.template(),
        sph_state: native.SPHState, sph_info: native.SPHInfo,
    ):
        original(i_p, j_p, i_b, ret, sph_state, sph_info)
        offset = sph_state.particles_reordered.pos[i_p, i_b] - sph_state.particles_reordered.pos[j_p, i_b]
        j_o = sph_state.hash_grid.particles_idx[j_p, i_b]
        volume_j = sph_info.particles.mass[j_o] / sph_info.particles.rho[j_o]
        gradient = native.func_cubic_kernel_derivative(
            offset, sph_info.support_radius[None], sph_info.kernel_norm[None],
            sph_info.kernel_dist_min[None],
        )
        ret.acc += gs.qd_float(coefficient) / sph_info.support_radius[None] * volume_j * gradient

    class FreeDropCohesion:
        def bind(self):
            solver = scene.sim.sph_solver
            if scene.sim.rigid_solver.is_active or solver.sph_state.particles.pos.shape[1] != 1:
                raise ValueError("This private cohesion field supports only one free drop")
            if solver.sph_info.particles.surface_tension.to_numpy().any():
                raise ValueError("Disable standard CSF before binding the cohesion candidate")
            rho = solver.sph_info.particles.rho.to_numpy()
            np.testing.assert_allclose(rho, density_kg_m3, rtol=1e-6)
            h = float(solver.sph_info.support_radius.to_numpy())
            self.support_radius_m = h

        def close(self):
            if native.func_task_compute_non_pressure_forces is not cohesive_neighbor:
                raise RuntimeError("The private native neighbor binding changed unexpectedly")
            native.func_task_compute_non_pressure_forces = original

    native.func_task_compute_non_pressure_forces = cohesive_neighbor
    return FreeDropCohesion()
