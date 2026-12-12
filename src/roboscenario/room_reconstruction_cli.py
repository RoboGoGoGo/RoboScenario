"""Capture, reconstruct, and evaluate reusable metric room inputs locally."""

import argparse
import json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan")
    scan.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    scan.add_argument("--output", required=True)
    scan.add_argument("--width", type=int, default=384)
    scan.add_argument("--height", type=int, default=288)
    scan.add_argument("--samples", type=int, default=24)
    scan.add_argument(
        "--validation-from",
        help="Retain earlier queries as development and capture six new reserved views",
    )
    scan.add_argument("--validation-seed", type=int, default=20261212)
    importer = sub.add_parser("import-rgbd")
    importer.add_argument("source_manifest")
    importer.add_argument("--output", required=True)
    build = sub.add_parser("build")
    build.add_argument("--capture", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--voxel-size", type=float, default=0.03)
    build.add_argument("--evaluate-heldout", action="store_true")
    native = sub.add_parser("native")
    native.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    native.add_argument("--surface", required=True)
    native.add_argument("--output", required=True)
    exercise = sub.add_parser("exercise")
    exercise.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    exercise.add_argument("--candidate", required=True)
    exercise.add_argument("--output", required=True)
    exercise.add_argument("--width", type=int, default=256)
    exercise.add_argument("--height", type=int, default=192)
    exercise.add_argument("--samples", type=int, default=16)
    campaign = sub.add_parser("all")
    campaign.add_argument("--output", required=True)
    campaign.add_argument("--captures", help="JSON mapping each room name to a capture directory")
    campaign.add_argument("--voxel-size", type=float, default=0.03)
    campaign.add_argument("--width", type=int, default=256)
    campaign.add_argument("--height", type=int, default=192)
    campaign.add_argument("--samples", type=int, default=16)
    args = parser.parse_args(argv)
    if args.command == "scan":
        from .room_scan_capture import capture_room_scan

        value = capture_room_scan(
            args.room,
            args.output,
            width=args.width,
            height=args.height,
            samples=args.samples,
            validation_from=args.validation_from,
            validation_seed=args.validation_seed,
        )
        print(
            json.dumps(
                dict(
                    capture=args.output,
                    frames=len(value["frames"]),
                    provenance=value["provenance"]["kind"],
                )
            )
        )
    elif args.command == "import-rgbd":
        from .room_rgbd_capture import import_rgbd

        value = import_rgbd(args.source_manifest, args.output)
        print(json.dumps(dict(capture=args.output, frames=len(value["frames"]))))
    elif args.command == "build":
        from .room_reconstruction_pipeline import build_reconstruction

        result = build_reconstruction(
            args.capture,
            args.output,
            voxel_size=args.voxel_size,
            evaluate_heldout=args.evaluate_heldout,
        )
        print(
            json.dumps(
                {
                    key: result[key]
                    for key in ("built", "passed", "heldout_evaluated", "wall_seconds")
                }
            )
        )
        return 0 if result["passed"] else 1
    elif args.command == "native":
        from .room_reconstruction_native import qualify_native_reconstruction

        result = qualify_native_reconstruction(args.room, args.surface, args.output)
        print(json.dumps({key: result[key] for key in ("room", "passed", "candidate_finite")}))
        return 0 if result["passed"] else 1
    elif args.command == "exercise":
        from pathlib import Path

        from .reconstructed_room import exercise_reconstructed_room

        qualification = json.loads((Path(args.candidate) / "qualification.json").read_text())
        if qualification["room"] != args.room:
            raise ValueError("Candidate room differs from the selected runtime")

        result = exercise_reconstructed_room(
            args.candidate, args.output, width=args.width, height=args.height, samples=args.samples
        )
        if result["room"] != args.room:
            raise ValueError("Candidate room differs from the selected runtime")
        print(json.dumps(result))
        return 0 if result["passed"] else 1
    elif args.command == "all":
        from .room_reconstruction_campaign import run_campaign

        result = run_campaign(
            args.output,
            captures=args.captures,
            voxel_size=args.voxel_size,
            width=args.width,
            height=args.height,
            samples=args.samples,
        )
        print(json.dumps({key: result[key] for key in ("completed", "passed", "wall_seconds")}))
        return 0 if result["passed"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
