#!/usr/bin/env python3
"""Static full CAD sink / native DFSPH contact diagnostic. No episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

from roboscenario.utility_sink_liquid import UtilitySinkLiquid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--particle-size", type=float, choices=(0.008, 0.012), default=0.012)
    parser.add_argument("--substep", type=float, choices=(0.001, 0.002), default=0.002)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    hashes = {}
    for name in ("utility_sink_liquid.py", "liquid_quality.py", "cad_assembly.py"):
        shutil.copy2(source / name, args.output / "sources" / name)
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    started = time.monotonic()
    trial = UtilitySinkLiquid(particle_size=args.particle_size, substep=args.substep)
    print(
        json.dumps(
            dict(
                stage="compiled",
                initial_particles=trial.initial_count,
                initial_mass_kg=trial.initial_mass,
                elapsed_s=time.monotonic() - started,
            )
        ),
        flush=True,
    )
    rows = []
    for index in range(10):
        trial.advance(10)
        row = trial.metrics(exact_surface=True)
        rows.append(row)
        (args.output / "progress.json").write_text(
            json.dumps(dict(rows=rows, provenance=trial.provenance()), indent=2) + "\n"
        )
        assert row["finite"] and row["particles"] == trial.initial_count
        assert abs(row["active_mass_kg"] - trial.initial_mass) < 1e-6
        assert row["below_bowl_floor"] == 0 and row["outside_bowl_footprint"] == 0
        assert row["independent_surface_check"]["finite"]
        assert row["independent_surface_check"]["max_inside_enamel_m"] < 0.004
        assert row["independent_surface_check"]["max_inside_stopper_m"] < 0.004
        assert row["solver_quality"]["finite"]
        if index >= 2:
            assert row["solver_quality"]["density_solve_converged"]
            assert row["solver_quality"]["mean_density_residual_percent"] < 0.5
        print(
            json.dumps(
                dict(
                    time_s=row["time_s"],
                    mass_kg=row["active_mass_kg"],
                    maximum_enamel_overlap_m=row["independent_surface_check"][
                        "max_inside_enamel_m"
                    ],
                    elapsed_s=time.monotonic() - started,
                )
            ),
            flush=True,
        )
    assert hashes == {
        name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
    }
    result = dict(
        passed=True,
        rows=rows,
        implementation_sha256=hashes,
        provenance=trial.provenance(),
        elapsed_s=time.monotonic() - started,
        scope="One-second static full-bowl containment, conserved native active mass and independent current-position enamel surface checks. This alone does not qualify liquid resolution, faucet flow, material mixing, robots or the current room.",
        current_room_promoted=False,
        generated_episodes=0,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(dict(passed=True, output=str(args.output))), flush=True)


if __name__ == "__main__":
    main()
