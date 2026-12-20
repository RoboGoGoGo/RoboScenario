"""Open the RoboScenario workspace or collect, score and replay robot attempts."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def main(argv=None):
    args_in = sys.argv[1:] if argv is None else argv
    if args_in and args_in[0] == "sensors":
        from .sensor_capture import main as sensors_main

        return sensors_main(args_in[1:])
    if args_in and args_in[0] == "physics":
        from .physics import main as physics_main

        return physics_main(args_in[1:])
    if args_in and args_in[0] == "panda":
        from .panda_physics import main as panda_main

        return panda_main(args_in[1:])
    if args_in and args_in[0] == "panda-mug":
        from .panda_mug import main as mug_main

        return mug_main(args_in[1:])
    if args_in and args_in[0] == "panda-drawer":
        from .panda_drawer import main as drawer_main

        return drawer_main(args_in[1:])
    if args_in and args_in[0] == "tasks":
        from .task_catalog import main as tasks_main

        return tasks_main(args_in[1:])

    if args_in and args_in[0] == "vla":
        from .panda_vla import main as vla_main

        return vla_main(args_in[1:])
    if args_in and args_in[0] == "mobile":
        from .mobile_trials import main as mobile_main

        return mobile_main(args_in[1:])
    if args_in and args_in[0] == "scara":
        from .scara_trials import main as scara_main

        return scara_main(args_in[1:])
    if args_in and args_in[0] == "curriculum":
        from .curriculum.__main__ import main as curriculum_main

        return curriculum_main(args_in[1:])
    parser = argparse.ArgumentParser(
        prog="roboscenario",
        description=__doc__,
        epilog="Use roboscenario COMMAND --help for the options of each command.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--port", type=int, default=8766, help="Local browser port (default: 8766)")
    parser.add_argument("--workspace", type=Path, help="Store background viewer logs here")
    parser.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening it"
    )
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    lifecycle = parser.add_mutually_exclusive_group()
    lifecycle.add_argument(
        "--check", action="store_true", help="Check the task catalog without starting a server"
    )
    lifecycle.add_argument(
        "--background", action="store_true", help="Open the app and return once it is listening"
    )
    lifecycle.add_argument(
        "--stop", action="store_true", help="Stop the background server for this workspace and port"
    )
    parser.add_argument("--server-instance", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("sensors", help="Discover, record and verify robot cameras and lidar")
    sub.add_parser("physics", help="Collect and replay RoboPhysics batches")
    sub.add_parser("panda", help="Collect and audit matched Panda transfers")
    sub.add_parser("panda-mug", help="Collect and replay Panda mug transfers")
    sub.add_parser("panda-drawer", help="Collect and replay Panda drawer closures")
    sub.add_parser("tasks", help="List Panda programs, workspace tasks and room candidates")
    sub.add_parser("vla", help="Export and audit calibrated vision-language-action data")
    sub.add_parser("mobile", help="Run and replay matched kinematic docking tasks")
    sub.add_parser("scara", help="Collect and replay physical relay transfers")
    sub.add_parser("curriculum", help="Generate task candidates, score episodes and plan practice")
    room = sub.add_parser("room", help="List RoboAssets layouts or inspect their task candidates")
    room.add_argument("environment", nargs="?", help="RoboAssets layout ID")
    room.add_argument("--archive", type=Path, help="Read a local RoboAssets environments.zip file")
    room.add_argument("--payload-kg", type=float, help="Include lift goals up to this payload")
    room.add_argument("--probe", metavar="COMPONENT", help="Test a joint with direct effort")
    room.add_argument("--effort", type=float, help="Force in N or hinge torque in N m for --probe")
    room.add_argument("--steps", type=int, help="Physics steps per probe condition (default 150)")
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
                from .viewer import app_url
                from .workspace import catalog, describe

                scenes = catalog()
                initial = describe(scenes[0]["id"])
                result = {
                    "workspace": str(workspace),
                    "url": app_url(args.port),
                    "scene": initial["id"],
                    "scenes": len(scenes),
                    "tasks": sum(scene["tasks"] + 1 for scene in scenes),
                }
            elif args.background or args.stop:
                from .server_control import start_background, stop_background

                if args.stop:
                    return stop_background(port=args.port, workspace=workspace)
                return start_background(
                    port=args.port,
                    workspace=workspace,
                    checkout=checkout,
                    no_browser=args.no_browser,
                )
            else:
                from .viewer import serve

                return serve(
                    port=args.port,
                    workspace=workspace,
                    no_browser=args.no_browser,
                    server_instance=args.server_instance,
                    checkout=checkout,
                )
        elif args.command == "room":
            from dataclasses import asdict

            from .asset_inputs import approaches, environment_names
            from .asset_room import from_environment

            if args.probe is None and (args.effort is not None or args.steps is not None):
                raise ValueError("--effort and --steps require --probe")
            if args.environment is None:
                if args.probe is not None or args.payload_kg is not None:
                    raise ValueError("Choose a RoboAssets environment first")
                result = {"environments": environment_names(args.archive)}
            else:
                layout = from_environment(
                    args.environment, archive=args.archive, payload_kg=args.payload_kg
                )
                if args.probe is not None:
                    if args.effort is None:
                        raise ValueError("Specify --effort for a joint probe")
                    result = layout.probe(
                        args.probe,
                        effort=args.effort,
                        steps=150 if args.steps is None else args.steps,
                    )
                else:
                    result = {
                        "environment": layout.name,
                        "placements": len(layout.places),
                        "approaches": [
                            {
                                "robot": unit.name,
                                "dock": station.name,
                                "payload": [p.name for p in items],
                            }
                            for unit, station, items in approaches(layout)
                        ],
                        "payload_kg": args.payload_kg,
                        "candidates": [asdict(task) for task in layout.tasks],
                    }
        else:
            parser.error("Place the command before its options")
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except ModuleNotFoundError as error:
        if error.name and error.name.split(".")[0] == "roboassets":
            print("Install the room tools with pip install -U '.[assets]'", file=sys.stderr)
            return 2
        raise
    except (ValueError, TypeError, OSError, ImportError, KeyError) as error:
        print(f"roboscenario: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
