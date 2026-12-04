"""Generate and inspect programmed robot experiences locally."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .scenario import Scenario


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("describe", help="Describe the supported recipe and default bounded job")
    generate = sub.add_parser("generate", help="Run actual robot controls and retain all attempts")
    generate.add_argument(
        "--config", type=Path, help="Scenario job JSON; defaults to three attempts"
    )
    generate.add_argument("--output", required=True, type=Path)
    generate.add_argument(
        "--report", action="store_true", help="Build RoboGoGoGo's offline inspector"
    )
    generate.add_argument(
        "--dry-run", action="store_true", help="Validate only; no simulator or writes"
    )
    inspect = sub.add_parser("inspect", help="Verify a job's recordings and print its summary")
    inspect.add_argument("directory", type=Path)
    export = sub.add_parser("export-policy", help="Create the native RoboPolicy dataset index")
    export.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "describe":
            result = Scenario().to_dict()
        elif args.command == "generate":
            scenario = (
                Scenario.from_dict(json.loads(args.config.read_text()))
                if args.config
                else Scenario()
            )
            if args.dry_run:
                result = {
                    "scenario": scenario.to_dict(),
                    "attempts": len(list(scenario.attempts())),
                    "max_transitions": len(list(scenario.attempts())) * scenario.max_steps,
                    "output": str(args.output),
                    "executed": False,
                }
            else:
                from .generate import generate

                result = generate(scenario, args.output, report=args.report)
                if result["errors"]:
                    print(json.dumps(result, indent=2))
                    return 1
        elif args.command == "export-policy":
            from .generate import export_policy_dataset

            result = export_policy_dataset(args.directory)
        else:
            from robogogogo.workbench.episodes import Episode

            from .generate import sha256

            result = json.loads((args.directory / "summary.json").read_text())
            for row in result["episodes"]:
                name = row.get("episode")
                if name is None:
                    continue
                if not isinstance(name, str) or Path(name).name != name:
                    raise ValueError("Episode must be a local archive filename")
                path = args.directory / name
                if path.is_symlink() or sha256(path) != row["episode_sha256"]:
                    raise ValueError("Episode file changed since generation")
                Episode(path)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, ImportError, KeyError) as error:
        print(f"roboscenario: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
