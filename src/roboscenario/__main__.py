"""Generate and inspect programmed robot experiences locally."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .scenario import Scenario


def generation_scenario(config=None, program=None):
    if config is not None and program is not None:
        raise ValueError("Choose either a scenario --config or a composer --program")
    if program is not None:
        from .composition import Program

        value = Program(json.loads(Path(program).read_text())).to_dict()
        return Scenario(recipe="workcell-program-v1", program=value, max_steps=1600)
    if config:
        value = json.loads(Path(config).read_text())
        if value.get("schema") == "roboscenario-composition-v1":
            from .platform import get_registry

            registry = get_registry()
            resolved = registry.resolve(value)
            defaults = (
                registry.get(value["template"])["data"]["generation"]
                if value.get("template")
                else {
                    "max_steps": min(
                        1600, resolved.component(value["binding"])["data"]["max_steps"]
                    ),
                    "camera_size": 128,
                }
            )
            return Scenario(composition=value, **defaults)
        return Scenario.from_dict(value)
    return Scenario()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--port", type=int, default=8766, help="Local browser port (default: 8766)")
    parser.add_argument("--workspace", type=Path, help="Keep local generation runs here")
    parser.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening it"
    )
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--check", action="store_true", help="Show the workspace without starting a server"
    )
    sub = parser.add_subparsers(dest="command")
    registry = sub.add_parser(
        "components", help="List portable definitions from installed providers"
    )
    registry.add_argument(
        "--kind",
        choices=(
            "environment",
            "robot",
            "sensor_rig",
            "asset",
            "task",
            "skill",
            "program",
            "binding",
            "scenario",
        ),
    )
    resolve = sub.add_parser(
        "resolve", help="Resolve a component composition without starting a simulator"
    )
    resolve.add_argument("config", type=Path)
    sub.add_parser("describe", help="Describe the supported recipe and default bounded job")
    generate = sub.add_parser("generate", help="Run actual robot controls and retain all attempts")
    generate.add_argument(
        "--config", type=Path, help="Scenario job JSON; defaults to three attempts"
    )
    generate.add_argument("--program", type=Path, help="Program JSON saved by the task composer")
    generate.add_argument("--output", required=True, type=Path)
    generate.add_argument(
        "--report", action="store_true", help="Build RoboGoGoGo's offline inspector"
    )
    generate.add_argument(
        "--dry-run", action="store_true", help="Validate only; no simulator or writes"
    )
    generate.add_argument(
        "--live-output", type=Path, help="Publish native camera/state updates here"
    )
    generate.add_argument("--realtime", action="store_true", help="Pace controls for live viewing")
    inspect = sub.add_parser("inspect", help="Verify a job's recordings and print its summary")
    inspect.add_argument("directory", type=Path)
    export = sub.add_parser("export-policy", help="Create the native RoboPolicy dataset index")
    export.add_argument("directory", type=Path)
    bundle = sub.add_parser("export-bundle", help="Export a verified dataset ZIP for RoboGoGoGo")
    bundle.add_argument("directory", type=Path)
    bundle.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command is None:
            if not 1024 <= args.port <= 65535:
                raise ValueError("Port must be between 1024 and 65535")
            checkout = args.checkout.resolve() if args.checkout else None
            workspace = (
                (
                    args.workspace
                    or (
                        checkout / "runs/workspace"
                        if checkout
                        else Path.home() / ".local/share/roboscenario"
                    )
                )
                .expanduser()
                .resolve()
            )
            if args.check:
                result = {"workspace": str(workspace), "url": f"http://127.0.0.1:{args.port}/"}
            else:
                from .web import serve

                return serve(
                    port=args.port,
                    workspace=workspace,
                    checkout=checkout,
                    no_browser=args.no_browser,
                )
        elif args.command == "components":
            from .platform import get_registry

            result = get_registry().catalog()
            if args.kind:
                result["components"] = [
                    row for row in result["components"] if row["component"]["kind"] == args.kind
                ]
        elif args.command == "resolve":
            scenario = generation_scenario(args.config)
            if scenario.composition is None:
                from .authoring import upgrade_scenario

                scenario = upgrade_scenario(scenario)
            result = dict(job=scenario.to_dict(), task_config=scenario.task_config().to_dict())
        elif args.command == "describe":
            result = Scenario().to_dict()
        elif args.command == "generate":
            scenario = generation_scenario(args.config, args.program)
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

                result = generate(
                    scenario,
                    args.output,
                    report=args.report,
                    live_output=args.live_output,
                    realtime=args.realtime,
                )
                if result["errors"]:
                    print(json.dumps(result, indent=2))
                    return 1
        elif args.command == "export-bundle":
            from robogogogo.workbench.datasets import export_dataset_bundle

            from .generate import export_policy_dataset

            if not (args.directory / "dataset.json").exists():
                export_policy_dataset(args.directory)
            result = {
                "bundle": str(export_dataset_bundle(args.directory, args.output)),
                "uploaded": False,
            }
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
