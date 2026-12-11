"""Read-only diagnostics for the pinned Genesis 1.5.0 DFSPH workcell.

These fields describe the last native substep, before position advection and
rigid coupling. They are not a fresh density/SDF evaluation at rendered poses.
Free-surface kernel density loss is distinct from the pressure solve residual.
"""


def liquid_solver_metrics(solver, time_s):
    import numpy as np

    state, info = solver.sph_state, solver.sph_info
    active = state.particles.is_active.to_numpy().reshape(-1).astype(bool)

    def particles(field):
        return field.to_numpy().reshape(-1)[active]

    rho = particles(state.particles.rho)
    rho0 = particles(info.particles.rho)
    pressure = particles(state.particles.p)
    predicted = particles(state.particles.drho)
    distance = particles(state.boundary.surface_dist)
    finite = bool(
        len(rho)
        and all(np.isfinite(a).all() for a in (rho, rho0, pressure, predicted, distance))
        and (rho0 > 0).all()
    )
    result = dict(
        finite=finite,
        sample_time_s=max(0.0, time_s - float(info.substep_dt.to_numpy())),
        sample_phase="last_substep_before_advection_and_rigid_coupling",
        density_solve_passes=int(state.solve_loop.n_passes.to_numpy()),
        density_solve_converged=not bool(state.envs_solve.is_solving.to_numpy().any()),
    )
    if not finite:
        return result
    # Match func_store_density_error: pressure-free particles count only
    # compression; particles under pressure also count predicted expansion.
    residual = predicted - 1.0
    residual = np.where(pressure > 0, abs(residual), np.maximum(residual, 0))
    result.update(
        mean_density_residual_percent=float(residual.mean() * 100),
        max_density_residual_percent=float(residual.max() * 100),
        kernel_density_min_kg_m3=float(rho.min()),
        kernel_density_max_kg_m3=float(rho.max()),
        pressure_max_pa=float(pressure.max()),
        minimum_boundary_distance_m=float(distance.min()),
        maximum_boundary_penetration_m=float(max(0.0, -distance.min())),
        penetrating_particles=int((distance < 0).sum()),
    )
    return result
