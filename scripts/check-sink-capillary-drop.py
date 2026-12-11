#!/usr/bin/env python3
"""Independent free-drop surface-tension diagnostic, without sink contacts."""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
import time
from pathlib import Path

import genesis as gs
import numpy as np
import trimesh

from roboscenario.capillary_drop import drop_moments, fit_shape_frequency, rayleigh_frequency
from roboscenario.liquid_properties import WATER_20C


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--particle-size", type=float, default=0.001)
    parser.add_argument("--substep", type=float, default=0.00025)
    parser.add_argument("--surface-tension-control", action="store_true")
    parser.add_argument("--capillary-model", choices=("standard", "cohesion", "energy-normal", "bikernel"), default="standard")
    parser.add_argument("--numerical-viscosity", type=float, choices=(0, 1e-5, 1e-4), default=0)
    parser.add_argument("--pressure-error-percent",type=float,choices=(.1,.01,.001),default=.1)
    parser.add_argument("--max-pressure-iterations",type=int,choices=(100,500),default=100)
    parser.add_argument("--pressure-warm-start-scale",type=float,choices=(0,.5),default=.5)
    args = parser.parse_args()
    if args.particle_size not in (0.0005, 0.001) or args.substep not in (0.000125, 0.00025):
        parser.error("Choose a declared droplet spatial/temporal resolution")
    if args.surface_tension_control and args.capillary_model != "standard":
        parser.error("The zero-force control cannot also enable a capillary extension")
    if importlib.metadata.version("genesis-world") != "1.5.0":
        raise ValueError("Use the pinned native Genesis 1.5 profile")
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    hashes = {}
    for name in ("capillary_drop.py", "liquid_properties.py", "capillary_cohesion.py", "capillary_surface_energy.py", "capillary_bikernel.py"):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    radius, stretch, dt = 0.008, 1.0625, 0.0025
    # Each diameter is an exact multiple of both declared particle spacings.
    # The pinned regular mesh sampler uses linspace across its bounding box:
    # nonintegral extents would squeeze or expand its nominal particle volume.
    # Radius in the analytic reference is derived from actual native mass.
    # No active particle setters, emitters, walls or subsequent forcing.
    mesh = trimesh.creation.icosphere(subdivisions=4, radius=radius)
    mesh.apply_scale((1, 1, stretch))
    mesh_path = args.output / "initial-ellipsoid.obj"
    mesh.export(mesh_path)
    gs.init(backend=gs.cpu, logging_level="warning", seed=37)
    started = time.monotonic()
    scene = gs.Scene(
        sim_options=gs.options.SimOptions(
            dt=dt, substeps=round(dt / args.substep), gravity=(0, 0, 0)
        ),
        sph_options=gs.options.SPHOptions(
            particle_size=args.particle_size,
            max_density_error_percent=args.pressure_error_percent,
            max_divergence_error=args.pressure_error_percent,
            max_density_solver_iterations=args.max_pressure_iterations,
            max_divergence_solver_iterations=args.max_pressure_iterations,
            lower_bound=(-0.03, -0.03, -0.03),
            upper_bound=(0.03, 0.03, 0.03),
        ),
        show_viewer=False,
    )
    material = WATER_20C.genesis_sph_parameters()
    material["mu"] += args.numerical_viscosity
    if args.surface_tension_control or args.capillary_model != "standard":
        material["surface_tension"] = 0
    water = scene.add_entity(
        gs.morphs.Mesh(file=str(mesh_path.resolve()), convexify=False, decimate=False),
        material=gs.materials.SPH.Liquid(**material),
    )
    cohesion = None
    if args.capillary_model == "cohesion":
        from roboscenario.capillary_cohesion import native_free_drop_cohesion

        cohesion = native_free_drop_cohesion(
            scene,
            density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m,
        )
    elif args.capillary_model == "energy-normal":
        from roboscenario.capillary_surface_energy import native_surface_energy

        cohesion = native_surface_energy(scene, density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m)
    elif args.capillary_model == "bikernel":
        from roboscenario.capillary_bikernel import native_bikernel

        cohesion = native_bikernel(scene,density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m)
    rows, failure = [], None
    try:
        scene.build()
        if cohesion is not None:
            cohesion.bind()
        solver = scene.sim.sph_solver
        # A solver-only initialization ablation: no particle state or physical
        # properties are edited. The installed engine and room workers stay intact.
        solver.sph_info.warm_start_scale.from_numpy(np.asarray(args.pressure_warm_start_scale,dtype=np.float32))
        assert abs(float(solver.sph_info.warm_start_scale.to_numpy())-args.pressure_warm_start_scale)<1e-7
        masses = solver.sph_info.particles.mass.to_numpy().reshape(-1).copy()
        initial_mass = float(masses.sum())
        initial = water.get_particles_pos().detach().cpu().numpy().reshape(-1, 3)
        initial_spacing = [float(np.diff(np.unique(initial[:, axis])).min()) for axis in range(3)]
        np.testing.assert_allclose(initial_spacing, args.particle_size, rtol=2e-6)
        equivalent_radius = float((3 * initial_mass / (4 * np.pi * WATER_20C.density_kg_m3)) ** (1 / 3))
        reference = rayleigh_frequency(
            radius_m=equivalent_radius,
            density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m,
        )
        for tick in range(321):
            p = water.get_particles_pos().detach().cpu().numpy().reshape(-1, 3)
            v = water.get_particles_vel().detach().cpu().numpy().reshape(-1, 3)
            row = drop_moments(p, v, masses)
            row.update(time_s=tick * dt, elapsed_wall_s=time.monotonic() - started)
            rows.append(row)
            if tick:
                native_rho = solver.sph_state.particles.rho.to_numpy().reshape(-1)
                pressure = solver.sph_state.particles.p.to_numpy().reshape(-1)
                row["native_last_substep_density_kg_m3"] = dict(
                    minimum=float(native_rho.min()), maximum=float(native_rho.max()),
                    median=float(np.median(native_rho)),
                )
                row["native_last_substep_maximum_pressure_pa"] = float(pressure.max())
                density_prediction = solver.sph_state.particles_reordered.drho.to_numpy().reshape(-1)
                solved_pressure = solver.sph_state.particles_reordered.p.to_numpy().reshape(-1)
                error = np.where(solved_pressure>0,np.abs(density_prediction-1),np.maximum(density_prediction-1,0))
                row["native_last_substep_pressure_error_percent"] = float(error.mean()*100)
                row["native_last_substep_pressure_passes"] = int(solver.sph_state.solve_loop.n_passes.to_numpy())
            if not solver.sph_state.particles.is_active.to_numpy().all():
                raise AssertionError("The fixed droplet changed active particle count")
            if not np.array_equal(masses, solver.sph_info.particles.mass.to_numpy().reshape(-1)):
                raise AssertionError("Native particle masses changed")
            if np.abs(p).max() >= 0.025:
                raise AssertionError("Droplet approaches artificial domain walls")
            if tick % 20 == 0:
                print(json.dumps(row), flush=True)
                (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
            if tick in (0, 320):
                np.savez(args.output / f"native-state-{tick:04d}.npz", positions_m=p, velocities_m_s=v, masses_kg=masses)
            if tick < 320:
                scene.step()
        fit = fit_shape_frequency(
            [r["time_s"] for r in rows], [r["axisymmetric_shape_mode"] for r in rows]
        )
        relative_error = abs(fit.get("fitted_frequency_hz", 0) / reference - 1)
        assert hashes == {
            name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
        }
        result = dict(
            diagnostic_completed=True,
            reference=dict(
                mode=2, frequency_hz=reference, mass_equivalent_radius_m=equivalent_radius,
                authored_radius_m=radius, initial_axial_stretch=stretch,
                authored_semi_axes_m=[radius, radius, radius * stretch],
                density_kg_m3=WATER_20C.density_kg_m3,
                surface_tension_n_m=WATER_20C.surface_tension_n_m,
                physical_viscous_decay_per_s=5 * WATER_20C.kinematic_viscosity_m2_s / equivalent_radius**2,
                url="https://doi.org/10.1007/s00348-024-03926-6",
                assumptions="Small-amplitude, inviscid, nonrotating free drop with negligible external density",
            ),
            fit=fit,
            frequency_relative_error=relative_error,
            capillary_frequency_within_10_percent=bool(fit["oscillation_observed"] and relative_error <= 0.1),
            water_properties=WATER_20C.describe(),
            surface_tension_disabled_control=args.surface_tension_control,
            native_material_parameters=material,
            capillary_model=args.capillary_model,
            numerical_viscosity_m2_s=args.numerical_viscosity,
            numerical_viscosity_is_physical_water=False,
            pressure_error_percent=args.pressure_error_percent,
            max_pressure_iterations=args.max_pressure_iterations,
            pressure_warm_start_scale=args.pressure_warm_start_scale,
            capillary_extension_used=cohesion is not None,
            particle_size_m=args.particle_size,
            native_substep_s=args.substep,
            particles=len(masses),
            initial_mass_kg=initial_mass,
            initial_axis_spacing_m=initial_spacing,
            source_mesh_volume_m3=float(mesh.volume),
            source_sha256=hashes,
            initial_geometry_sha256=hashlib.sha256(mesh_path.read_bytes()).hexdigest(),
            rows=rows,
            surface_tension_calibrated=False,
            spatial_convergence_qualified=False,
            current_room_promoted=False,
            room_qualified=False,
            recording=False,
            generated_episodes=0,
        )
        (args.output / "diagnostic.json").write_text(json.dumps(result, indent=2) + "\n")
    except Exception as error:
        failure = repr(error)
        (args.output / "failure.json").write_text(json.dumps(dict(failure=failure, rows=rows), indent=2) + "\n")
        raise
    finally:
        gs.destroy()
        if cohesion is not None:
            cohesion.close()


if __name__ == "__main__":
    main()
