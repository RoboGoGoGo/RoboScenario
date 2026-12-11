#!/usr/bin/env python3
"""Bounded impact/resolution diagnostic; conservation is not a realism claim."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import numpy as np

from roboscenario.utility_sink_cad_flow import UtilitySinkCadFlow
from roboscenario.utility_sink_flow import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--particle-size", type=float, required=True)
    parser.add_argument("--substep", type=float, default=0.0005)
    parser.add_argument("--duration", type=float, choices=(0.9, 1.9), default=1.9)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    sources = {}
    for name in (
        "utility_sink_cad_flow.py",
        "utility_sink_flow.py",
        "cad_joint_dynamics.py",
        "finite_liquid_inlet.py",
        "liquid_properties.py",
        "liquid_quality.py",
        "cad_contact_urdf.py",
        "cad_urdf.py",
        "cad_contacts.py",
        "cad_assembly.py",
        "mesh_penetration.py",
    ):
        path = ROOT / "src/roboscenario" / name
        sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copy2(path, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    started = time.monotonic()
    trial = UtilitySinkCadFlow(args.output, particle_size=args.particle_size, substep=args.substep)
    rows = []
    try:
        samples = round(args.duration / 0.1)
        for stage in range(samples):
            if stage == 1:
                trial.set_open(True)
            trial.advance(10)
            row = trial.metrics(exact_surface=stage == 9 or stage == samples - 1)
            if row["active_particles"]:
                points, masses = trial.particles()
                active = (
                    trial.solver.sph_state.particles.is_active.to_numpy().reshape(-1).astype(bool)
                )
                velocity = (
                    trial.water.get_particles_vel().detach().cpu().numpy().reshape(-1, 3)[active]
                )
                speeds = np.linalg.norm(velocity, axis=1)
                row["particle_speed_m_s"] = dict(
                    zip(
                        ("median", "p95", "p99", "max"),
                        np.quantile(speeds, [0.5, 0.95, 0.99, 1]).tolist(),
                    )
                )
                row["kinetic_energy_j"] = float((masses * speeds**2).sum() / 2)
                np.savez(
                    args.output / f"tick-{trial.ticks:04d}.npz",
                    positions_m=points,
                    velocities_m_s=velocity,
                    mass_kg=masses,
                    particle_ids=np.flatnonzero(active),
                )
            row["elapsed_wall_s"] = time.monotonic() - started
            rows.append(row)
            result = dict(
                protocol="same CAD source, native joint dynamics, physical inlet and SI liquid properties; only resolution/substep differ",
                implementation_sha256=sources,
                requested_duration_s=args.duration,
                provenance=trial.provenance(),
                rows=rows,
                calibrated_water=False,
                room_qualified=False,
                recording=False,
                generated_episodes=0,
            )
            (args.output / "progress.json").write_text(json.dumps(result, indent=2) + "\n")
            assert row["finite"] and row["peak_valve_control_effort_nm"] <= 1.20001
            assert row["active_particles"] == row["emitted_particles"] == row["inlet_cursor"]
            assert abs(row["active_mass_kg"] - row["nominal_emitted_mass_kg"]) < 2e-6
            assert not row["inlet_exhausted"]
            if row["solver_quality"]:
                assert row["solver_quality"]["finite"]
            print(
                json.dumps(
                    dict(
                        time_s=row["time_s"],
                        particles=row["active_particles"],
                        spilled_kg=row["spilled_mass_kg"],
                        speed=row.get("particle_speed_m_s"),
                        elapsed_s=row["elapsed_wall_s"],
                    )
                ),
                flush=True,
            )
        assert sources == {
            name: hashlib.sha256((ROOT / "src/roboscenario" / name).read_bytes()).hexdigest()
            for name in sources
        }
        result["diagnostic_completed"] = True
        result["containment_qualified"] = False
        (args.output / "diagnostic.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        trial.gs.destroy()


if __name__ == "__main__":
    main()
