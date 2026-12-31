"""Open the RoboScenario workspace or collect, score and replay robot attempts."""

import argparse
import json
import sys
from pathlib import Path

from . import HOME, __version__


def main(argv=None):
    args_in = sys.argv[1:] if argv is None else argv
    if args_in and args_in[0] == "sensors":
        from .sensor_capture import main as sensors_main

        return sensors_main(args_in[1:])
    if args_in and args_in[0] == "physics":
        from .physics import main as physics_main

        return physics_main(args_in[1:])
    if args_in and args_in[0] == "lerobot":
        from .lerobot_export import main as lerobot_main

        return lerobot_main(args_in[1:])

    if args_in and args_in[0] == "recordings":
        from .recordings import main as recordings_main

        return recordings_main(args_in[1:])

    if args_in and args_in[0] == "routine":
        from .routines import main as routine_main

        return routine_main(args_in[1:])

    if args_in and args_in[0] == "collect":
        from .collect import main as collect_main

        return collect_main(args_in[1:])
    if args_in and args_in[0] == "task":
        from .tasks import main as task_main

        return task_main(args_in[1:])
    if args_in and args_in[0] == "tasks":
        from .task_catalog import main as tasks_main

        return tasks_main(args_in[1:])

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
    sub.add_parser("versions", help="Check installed pickup dependencies against pinned commits")
    sub.add_parser("lerobot", help="Export saved kitchen recordings as a LeRobot v3 dataset")
    sub.add_parser("recordings", help="Compare saved kitchen setups with this RoboAssets release")
    sub.add_parser("routine", help="Build a household routine from current kitchen recordings")
    sub.add_parser("collect", help="Record shuffled pickups with onboard and wrist cameras")
    sub.add_parser("task", help="Run an action on an object, e.g. task lift mug")
    sub.add_parser("tasks", help="List manipulation tasks or diagnostics")
    sub.add_parser("mobile", help="Run and replay matched kinematic docking tasks")
    sub.add_parser("scara", help="Collect and replay physical relay transfers")
    sub.add_parser("curriculum", help="Generate task candidates, score episodes and plan practice")
    room = sub.add_parser(
        "room", help="List active layouts or inspect a named RoboAssets environment"
    )
    room.add_argument("environment", nargs="?", help="RoboAssets layout ID")
    room.add_argument("--archive", type=Path, help="Read a local RoboAssets environments.zip file")
    room.add_argument("--payload-kg", type=float, help="Include lift goals up to this payload")
    room.add_argument("--probe", metavar="COMPONENT", help="Test a joint with direct effort")
    room.add_argument("--effort", type=float, help="Force in N or hinge torque in N m for --probe")
    room.add_argument("--steps", type=int, help="Physics steps per probe condition (default 150)")
    args = parser.parse_args(argv)
    try:
        if args.command == "versions":
            from .runtime import pickup_runtime

            result = pickup_runtime()
        elif args.command is None:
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
                from .shuffle import KITCHENS
                from .tasks import TASKS, round_setup
                from .viewer import app_url

                initial = round_setup(100)
                result = {
                    "workspace": str(workspace),
                    "url": app_url(args.port),
                    "scene": initial["scene"],
                    "scenes": len(KITCHENS),
                    "tasks": len(TASKS),
                    "actions": [task.action for task in TASKS],
                    "objects": len({t.asset for action in TASKS for t in action.targets}),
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
                # Explicit archives describe user-provided assets, outside the workspace.
                names = environment_names(args.archive) if args.archive else [HOME]
                result = {"environments": names}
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
