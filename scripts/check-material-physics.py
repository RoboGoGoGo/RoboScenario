"""Check native draping or pouring without recording episodes or image files.

Run with the isolated Genesis Python and PYTHONPATH=src. Diagnostics go to
stdout, native compilation logs to stderr. Liquid is intentionally a slow CPU
qualification, not a real-time robot task.
"""

import argparse
import contextlib
import json


def main():
    import sys

    from roboscenario.cloth_scene import ClothScene
    from roboscenario.material_scene import MaterialScene

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("cloth", "liquid"))
    parser.add_argument("--particle-size", type=float, choices=(0.008, 0.012), default=0.012)
    parser.add_argument(
        "--quality", action="store_true", help="Sample liquid solver quality every 10 ms."
    )
    args = parser.parse_args()
    with contextlib.redirect_stdout(sys.stderr):
        scene = (
            ClothScene()
            if args.mode == "cloth"
            else MaterialScene(args.mode, liquid_particle_size=args.particle_size)
        )
    try:
        peak_strain = 0.0
        quality = dict(
            samples=0,
            unconverged_samples=0,
            peak_mean_density_residual_percent=0.0,
            peak_boundary_penetration_m=0.0,
            maximum_density_solve_passes=0,
            total_native_step_wall_seconds=0.0,
            maximum_native_step_wall_seconds=0.0,
        )
        ticks = 400 if args.mode == "liquid" else 260
        settle_ticks = 30 if args.mode == "liquid" else 120
        batch = 1 if args.quality and args.mode == "liquid" else 10
        for first in range(0, ticks, batch):
            scene.target = (1.8 if args.mode == "liquid" else 0.12) if first >= settle_ticks else 0
            with contextlib.redirect_stdout(sys.stderr):
                scene.advance(batch)
            metrics = scene.metrics()
            if args.quality and args.mode == "liquid":
                sample = metrics["solver_quality"]
                quality["samples"] += 1
                quality["unconverged_samples"] += not sample["density_solve_converged"]
                quality["peak_mean_density_residual_percent"] = max(
                    quality["peak_mean_density_residual_percent"],
                    sample["mean_density_residual_percent"],
                )
                quality["peak_boundary_penetration_m"] = max(
                    quality["peak_boundary_penetration_m"],
                    sample["maximum_boundary_penetration_m"],
                )
                quality["maximum_density_solve_passes"] = max(
                    quality["maximum_density_solve_passes"], sample["density_solve_passes"]
                )
                quality["total_native_step_wall_seconds"] += scene.step_seconds
                quality["maximum_native_step_wall_seconds"] = max(
                    quality["maximum_native_step_wall_seconds"], scene.step_seconds
                )
            peak_strain = max(peak_strain, metrics.get("max_edge_strain", 0))
            clock = float(scene.data.time) if args.mode == "cloth" else scene.ticks * 0.01
            print(json.dumps(dict(mode=args.mode, time_s=clock, **metrics)), flush=True)
            assert metrics["finite"] and metrics["retained_particle_count"]
        if args.mode == "cloth":
            assert metrics["vertical_extent_m"] > 0.10
            assert metrics["max_edge_strain"] < 0.01
            assert peak_strain < 0.05
            assert metrics["fixture_position"] > 0.10
        else:
            assert metrics["active_particles"] == metrics["particles"]
            assert (
                abs(
                    sum(metrics[k] for k in ("source_ml", "received_ml", "outside_ml"))
                    - metrics["total_ml"]
                )
                < 1e-6
            )
            assert metrics["received_ml"] / metrics["total_ml"] > 0.85
            if args.quality:
                print(json.dumps(dict(liquid_quality=quality, recording=False)), flush=True)
                assert quality["unconverged_samples"] == 0
                assert quality["peak_mean_density_residual_percent"] <= 0.1 + 1e-4
                # A coarse resolution check, not a sub-millimetre contact claim.
                assert quality["peak_boundary_penetration_m"] <= args.particle_size / 2
        print(
            json.dumps(
                dict(passed=True, mode=args.mode, recording=False, peak_edge_strain=peak_strain)
            ),
            flush=True,
        )
    finally:
        scene.close()


if __name__ == "__main__":
    main()
