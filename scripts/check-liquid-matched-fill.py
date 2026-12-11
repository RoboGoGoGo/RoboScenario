"""Native equal-volume liquid resolution diagnostic; no robot recordings.

Both resolutions sample the same 96 x 96 x 120 mm initial water block. With
regular particles this is 2,160 particles at 8 mm or 640 at 12 mm, giving the
same 1,105.92 mL and 1.10592 kg at native density 1,000 kg/m3. This is a
controlled sensitivity comparison, not a proof of resolution convergence.
"""

import argparse
import contextlib
import hashlib
import json
import sys
import time
from pathlib import Path

from roboscenario.material_scene import MaterialScene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--particle-size", type=float, choices=(0.008, 0.012), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with contextlib.redirect_stdout(sys.stderr):
        scene = MaterialScene(
            "liquid", liquid_particle_size=args.particle_size, liquid_fill="matched-block"
        )
    try:
        initial = scene.metrics()
        expected = 2160 if args.particle_size == 0.008 else 640
        assert initial["particles"] == expected
        assert abs(initial["total_ml"] - 1105.92) < 1e-6
        assert scene.material.material.rho == 1000 and scene.material.material.sampler == "regular"
        samples = []
        quality = dict(
            unconverged_samples=0,
            samples=0,
            peak_mean_density_residual_percent=0.0,
            peak_boundary_penetration_m=0.0,
            maximum_density_solve_passes=0,
        )
        started = time.monotonic()
        for tick in range(400):
            scene.target = 1.8 if tick >= 30 else 0
            with contextlib.redirect_stdout(sys.stderr):
                scene.advance(1)
            metrics = scene.metrics()
            assert metrics["finite"] and metrics["retained_particle_count"]
            assert metrics["active_particles"] == expected
            assert (
                abs(sum(metrics[k] for k in ("source_ml", "received_ml", "outside_ml")) - 1105.92)
                < 1e-6
            )
            q = metrics["solver_quality"]
            quality["samples"] += 1
            quality["unconverged_samples"] += not q["density_solve_converged"]
            for aggregate, key in (
                ("peak_mean_density_residual_percent", "mean_density_residual_percent"),
                ("peak_boundary_penetration_m", "maximum_boundary_penetration_m"),
                ("maximum_density_solve_passes", "density_solve_passes"),
            ):
                quality[aggregate] = max(quality[aggregate], q[key])
            if (tick + 1) % 50 == 0:
                row = {
                    key: metrics[key]
                    for key in ("source_ml", "received_ml", "outside_ml", "fixture_position")
                }
                row["time_s"] = (tick + 1) * 0.01
                samples.append(row)
                print(json.dumps(row), flush=True)
        assert metrics["received_ml"] / 1105.92 > 0.85
        assert quality["unconverged_samples"] == 0
        assert quality["peak_mean_density_residual_percent"] <= 0.1001
        assert quality["peak_boundary_penetration_m"] <= args.particle_size / 2
        receipt = dict(
            passed=True,
            particle_size_m=args.particle_size,
            fill_shape="matched-block",
            initial_dimensions_m=[0.096, 0.096, 0.12],
            initial_center_m=[-0.18, 0, 1.10],
            particles=expected,
            nominal_total_ml=initial["total_ml"],
            density_kg_m3=scene.material.material.rho,
            nominal_mass_kg=initial["total_ml"] * 1e-6 * scene.material.material.rho,
            samples=samples,
            solver_quality=quality,
            wall_seconds=time.monotonic() - started,
            simulation_seconds=4.0,
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            scope="Two-resolution equal-volume sensitivity diagnostic; no convergence, optical or material calibration claim.",
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps({k: v for k, v in receipt.items() if k != "samples"}), flush=True)
    finally:
        scene.close()


if __name__ == "__main__":
    main()
