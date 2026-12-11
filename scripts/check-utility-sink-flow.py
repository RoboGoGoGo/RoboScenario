#!/usr/bin/env python3
"""Check a native CAD valve and finite liquid inlet; no robot episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

from roboscenario.utility_sink_flow import UtilitySinkFlow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contact-policy", choices=("full", "cad"), default="full")
    parser.add_argument("--particle-size", type=float, default=0.004)
    parser.add_argument("--substep", type=float, default=0.0005)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    (args.output / "diagnostic-states").mkdir()
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    hashes = {}
    files = (
        "utility_sink_flow.py",
        "finite_liquid_inlet.py",
        "cad_urdf.py",
        "cad_joint_dynamics.py",
        "cad_contacts.py",
        "cad_assembly.py",
        "liquid_quality.py",
        "liquid_properties.py",
        "mesh_penetration.py",
    )
    if args.contact_policy == "cad":
        files += ("cad_contact_urdf.py", "utility_sink_cad_flow.py")
    for name in files:
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    start = time.monotonic()
    if args.contact_policy == "cad":
        from roboscenario.utility_sink_cad_flow import UtilitySinkCadFlow

        trial = UtilitySinkCadFlow(args.output, particle_size=args.particle_size, substep=args.substep)
    else:
        if args.particle_size != 0.004 or args.substep != 0.0005:
            raise ValueError("Full-mesh reference uses its original 4 mm / 0.5 ms profile")
        trial = UtilitySinkFlow(args.output)
    rows = []
    print(json.dumps(dict(stage="compiled", elapsed_s=time.monotonic() - start)), flush=True)

    def sample(phase, exact=False):
        row = trial.metrics(exact_surface=exact)
        row["phase"] = phase
        rows.append(row)
        if row["active_particles"]:
            import numpy as np

            points, masses = trial.particles()
            velocities = trial.water.get_particles_vel().detach().cpu().numpy().reshape(-1, 3)
            active = trial.solver.sph_state.particles.is_active.to_numpy().reshape(-1).astype(bool)
            velocities = velocities[active]
            row["maximum_particle_speed_m_s"] = float(np.linalg.norm(velocities, axis=1).max())
            row["kinetic_energy_j"] = float((masses * (velocities**2).sum(1)).sum() / 2)
            np.savez(
                args.output / "particles-last-checkpoint.npz", positions_m=points, mass_kg=masses
            )
            np.savez(
                args.output / "diagnostic-states" / f"tick-{trial.ticks:04d}.npz",
                positions_m=points,
                velocities_m_s=velocities,
                mass_kg=masses,
                particle_ids=np.flatnonzero(active),
            )
        (args.output / "progress.json").write_text(
            json.dumps(dict(rows=rows, provenance=trial.provenance()), indent=2) + "\n"
        )
        assert row["finite"] and row["peak_valve_control_effort_nm"] <= 1.20001
        assert row["active_particles"] == row["emitted_particles"] == row["inlet_cursor"]
        assert abs(row["active_mass_kg"] - row["nominal_emitted_mass_kg"]) < 2e-6
        assert (
            abs(
                row["contained_mass_kg"]
                + row["inflight_mass_kg"]
                + row["spilled_mass_kg"]
                - row["active_mass_kg"]
            )
            < 2e-6
        )
        assert not row["inlet_exhausted"]
        if row["solver_quality"] is not None:
            assert row["solver_quality"]["finite"]
        if exact and row["active_particles"]:
            assert max(row["independent_source_penetration_m"]) < 0.004
        print(
            json.dumps(
                dict(
                    phase=phase,
                    time_s=row["time_s"],
                    valve_fraction=row["valve_fraction"],
                    particles=row["active_particles"],
                    mass_kg=row["active_mass_kg"],
                    elapsed_s=time.monotonic() - start,
                )
            ),
            flush=True,
        )
        return row

    trial.advance(10)
    closed = sample("closed", True)
    assert closed["active_particles"] == 0
    trial.set_open(True)
    for index in range(18):
        trial.advance(10)
        opened = sample("opening", index == 17)
    assert opened["valve_fraction"] > 0.9 and opened["active_mass_kg"] > 0
    trial.set_open(False)
    for index in range(28):
        trial.advance(10)
        closing = sample("closing", trial.valve_fraction() <= 0.02 or index == 27)
        if closing["valve_fraction"] <= 0.02:
            break
    assert closing["valve_fraction"] <= 0.02
    count = closing["active_particles"]
    for index in range(3):
        trial.advance(10)
        final = sample("closed-settling", index == 2)
        assert final["active_particles"] == count, "A closed native valve emitted additional water"
    containment = (
        final["below_bowl_solid"] == 0
        and final["spilled_mass_kg"] <= trial.particle_size**3 * trial.liquid.density_kg_m3 + 2e-6
    )
    if args.contact_policy == "cad":
        assert containment, "The CAD contact candidate lost emitted water outside the bowl"
    assert hashes == {
        name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
    }
    result = dict(
        passed=True,
        contact_policy=args.contact_policy,
        final_basin_containment_passed=containment,
        maximum_closing_wait_s=2.8,
        rows=rows,
        implementation_sha256=hashes,
        provenance=trial.provenance(),
        scope="Standalone native CAD tap open/close controls gate a finite inlet; active water mass is conserved, existing particles are not recycled, and already emitted water keeps simulating after closure. Source-surface contacts are sampled independently. Not calibrated tap hydraulics, whole-room integration or robot pouring.",
        current_room_promoted=False,
        elapsed_s=time.monotonic() - start,
        generated_episodes=0,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(dict(passed=True, output=str(args.output))), flush=True)


if __name__ == "__main__":
    main()
