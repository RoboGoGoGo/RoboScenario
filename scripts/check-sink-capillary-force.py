#!/usr/bin/env python3
"""Audit the initial native capillary force independently, without time stepping."""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
from pathlib import Path

import genesis as gs
import numpy as np
import trimesh

from roboscenario.capillary_force_audit import initial_surface_force
from roboscenario.liquid_properties import WATER_20C


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--capillary-model", choices=("standard", "energy-normal", "bikernel"), default="standard")
    args = parser.parse_args()
    assert importlib.metadata.version("genesis-world") == "1.5.0"
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1]/"src/roboscenario/capillary_force_audit.py"
    shutil.copy2(source, args.output/source.name)
    shutil.copy2(__file__, args.output/Path(__file__).name)
    mesh = trimesh.creation.icosphere(subdivisions=4, radius=.008)
    mesh.apply_scale((1, 1, 1.0625))
    mesh_path = args.output/"initial-ellipsoid.obj"
    mesh.export(mesh_path)
    gs.init(backend=gs.cpu, logging_level="warning", seed=37)
    scene = gs.Scene(
        sim_options=gs.options.SimOptions(dt=.0025, substeps=10, gravity=(0, 0, 0)),
        sph_options=gs.options.SPHOptions(particle_size=.001,
            lower_bound=(-.03, -.03, -.03), upper_bound=(.03, .03, .03)),
        show_viewer=False,
    )
    parameters = WATER_20C.genesis_sph_parameters()
    hook, energy_source = None, None
    if args.capillary_model != "standard":
        parameters["surface_tension"] = 0
        energy_source = source.with_name("capillary_bikernel.py" if args.capillary_model == "bikernel" else "capillary_surface_energy.py")
        shutil.copy2(energy_source, args.output/energy_source.name)
    water = scene.add_entity(gs.morphs.Mesh(file=str(mesh_path.resolve()),
        convexify=False, decimate=False),
        material=gs.materials.SPH.Liquid(**parameters))
    if args.capillary_model == "energy-normal":
        from roboscenario.capillary_surface_energy import native_surface_energy

        hook = native_surface_energy(scene, density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m)
    elif args.capillary_model == "bikernel":
        from roboscenario.capillary_bikernel import native_bikernel

        hook = native_bikernel(scene,density_kg_m3=WATER_20C.density_kg_m3,
            surface_tension_n_m=WATER_20C.surface_tension_n_m)
    try:
        scene.build()
        if hook is not None:
            hook.bind()
        from genesis.engine.solvers import sph_solver as native

        solver = scene.sim.sph_solver
        state, info = solver.sph_state, solver.sph_info
        before = water.get_particles_pos().detach().cpu().numpy().copy()
        initial_velocity = water.get_particles_vel().detach().cpu().numpy().copy()
        assert not initial_velocity.any()
        native.kernel_reorder_particles(state)
        native.kernel_compute_rho_and_dfsph_factor(state, info, solver.sph_config)
        native.kernel_compute_non_pressure_forces(
            solver._sim.sim_state, state, info, solver.sph_config, solver._force_fields)
        indices = state.hash_grid.particles_idx.to_numpy().reshape(-1)
        positions = state.particles_reordered.pos.to_numpy().reshape(-1, 3)
        masses = info.particles.mass.to_numpy().reshape(-1)[indices]
        parameters = {name:float(getattr(info, field).to_numpy()) for name,field in (
            ("volume", "particle_volume"), ("support_radius", "support_radius"),
            ("kernel_norm", "kernel_norm"), ("minimum_distance", "kernel_dist_min"),
            ("minimum_normal", "surface_normal_min"))}
        parameters.update(rest_density=WATER_20C.density_kg_m3, tension=WATER_20C.surface_tension_n_m)
        cpu = initial_surface_force(positions, masses, **parameters)
        energy = None
        if args.capillary_model != "standard":
            if args.capillary_model == "bikernel":
                from roboscenario.capillary_bikernel import energy_and_forces
            else:
                from roboscenario.capillary_surface_energy import energy_and_forces

            energy, force = energy_and_forces(positions,masses/WATER_20C.density_kg_m3,
                support_radius_m=parameters["support_radius"],surface_tension_n_m=WATER_20C.surface_tension_n_m)
            cpu["acceleration"] = force/masses[:,None]
        observed = dict(density=state.particles_reordered.rho.to_numpy().reshape(-1),
            normal=state.particles_normal_reordered.to_numpy().reshape(-1, 3),
            acceleration=state.particles_reordered.acc.to_numpy().reshape(-1, 3))
        errors = {}
        for field, actual in observed.items():
            error = float(np.abs(actual-cpu[field]).max())
            scale = float(np.abs(cpu[field]).max())
            errors[field] = dict(maximum_absolute_error=error, maximum_scaled_error=error/max(scale, 1e-30))
            assert error <= 1e-4*scale + 1e-8, (field, errors[field])
        np.testing.assert_array_equal(water.get_particles_pos().detach().cpu().numpy(), before)
        np.testing.assert_array_equal(water.get_particles_vel().detach().cpu().numpy(), initial_velocity)
        force = masses[:, None]*observed["acceleration"]
        center = np.average(positions, weights=masses, axis=0)
        radial = positions-center
        radial /= np.linalg.norm(radial, axis=1)[:, None]
        radial_acc = np.einsum("ij,ij->i", observed["acceleration"], radial)
        surface_curvature = cpu["curvature"][cpu["surface"]]
        np.savez(args.output/"initial-force.npz", positions_m=positions, masses_kg=masses,
            native_acceleration_m_s2=observed["acceleration"], independent_acceleration_m_s2=cpu["acceleration"],
            native_normal_per_m=observed["normal"], native_density_kg_m3=observed["density"],
            independent_curvature_per_m=cpu["curvature"])
        result = dict(passed=True, implementation_audit_only=True, physical_water_qualified=False,
            capillary_model=args.capillary_model, surface_energy_j=energy,
            energy_helper_sha256=hashlib.sha256(energy_source.read_bytes()).hexdigest() if energy_source else None,
            native_version="genesis-1.5.0", source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            native_source_sha256=hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
            parameters=parameters, particles=len(masses), errors=errors,
            net_force_n=force.sum(0).tolist(),
            center_of_mass_acceleration_m_s2=(force.sum(0)/masses.sum()).tolist(),
            net_torque_nm=np.cross(positions-center, force).sum(0).tolist(),
            force_cancellation_ratio=float(np.linalg.norm(force.sum(0))/np.linalg.norm(force, axis=1).sum()),
            surface_curvature_percentiles_per_m=np.percentile(surface_curvature, [0, 5, 50, 95, 100]).tolist(),
            outward_accelerating_particles=int((radial_acc > 1e-5).sum()),
            maximum_acceleration_m_s2=float(np.linalg.norm(observed["acceleration"], axis=1).max()),
            no_time_steps=True, native_particle_positions_and_velocities_unchanged=True,
            installed_engine_modified=False, current_room_promoted=False, recording=False, generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result), flush=True)
    except Exception as error:
        (args.output/"failure.json").write_text(json.dumps(dict(passed=False, error=repr(error)), indent=2)+"\n")
        raise
    finally:
        if hook is not None:
            hook.close()
        scene.destroy()


if __name__ == "__main__":
    main()
