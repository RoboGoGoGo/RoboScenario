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
    args_in = sys.argv[1:] if argv is None else argv
    if args_in and args_in[0] == "physics":
        from .physics import main as physics_main

        return physics_main(args_in[1:])
    if args_in and args_in[0] == "panda":
        from .panda_physics import main as panda_main

        return panda_main(args_in[1:])
    if args_in and args_in[0] == "curriculum":
        from .curriculum.__main__ import main as curriculum_main

        return curriculum_main(args_in[1:])
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use roboscenario physics --help for shared scenes or roboscenario panda --help for Panda collection.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--port", type=int, default=8766, help="Local browser port (default: 8766)")
    parser.add_argument("--workspace", type=Path, help="Keep local generation runs here")
    parser.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening it"
    )
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    lifecycle = parser.add_mutually_exclusive_group()
    lifecycle.add_argument(
        "--check", action="store_true", help="Show the workspace without starting a server"
    )
    lifecycle.add_argument(
        "--background", action="store_true", help="Open the app and return once it is listening"
    )
    lifecycle.add_argument(
        "--stop", action="store_true", help="Stop the background server for this workspace and port"
    )
    parser.add_argument("--server-instance", help=argparse.SUPPRESS)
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
    room = sub.add_parser("room", help="List RoboAssets layouts or inspect their task candidates")
    room.add_argument("environment", nargs="?", help="RoboAssets layout ID")
    room.add_argument("--payload-kg", type=float, help="Include lift goals up to this payload")
    room.add_argument("--probe", metavar="COMPONENT", help="Test a joint with direct effort")
    room.add_argument("--effort", type=float, help="Force in N or hinge torque in N m for --probe")
    room.add_argument("--steps", type=int, help="Physics steps per probe condition (default 150)")
    scene = sub.add_parser("scene", help="Inspect or export a native room without running physics")
    scene.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    scene.add_argument("--assets", choices=("authored", "scanned"), help=argparse.SUPPRESS)
    scene.add_argument("--source-pillows", action="store_true", help=argparse.SUPPRESS)
    scene.add_argument(
        "--layout",
        choices=("original", "rover", "rover-source-storage", "rover-cad-dresser"),
        help=argparse.SUPPRESS,
    )
    scene.add_argument("--output", type=Path, help="Export a portable scene to a new directory")
    scene.add_argument(
        "--render",
        type=Path,
        help="Render reset geometry with window-bound area lighting to a new directory",
    )
    scene.add_argument("--camera", default="overview", help="Named native camera for --render")
    scene.add_argument(
        "--samples", type=int, default=32, help="Path samples per pixel for --render"
    )
    scene.add_argument("--width", type=int, default=768, help="Image width for --render")
    scene.add_argument("--height", type=int, default=512, help="Image height for --render")
    scene.add_argument(
        "--no-denoise", action="store_true", help="Keep raw path samples for --render"
    )
    scene.add_argument(
        "--components", action="store_true", help="Include existing-registry asset definitions"
    )
    observe = sub.add_parser("observe", help="Export synchronized native room RGB-D observations")
    observe.add_argument("room", choices=("living-room", "bedroom", "laundry"))
    observe.add_argument("--output", type=Path, required=True)
    observe.add_argument("--camera", action="append", dest="cameras")
    observe.add_argument("--width", type=int, default=256)
    observe.add_argument("--height", type=int, default=192)
    observe.add_argument("--samples", type=int, default=16)
    observe.add_argument("--denoise", action="store_true")
    observe.add_argument(
        "--illumination", choices=("daylight", "overcast", "evening"), default="daylight"
    )
    cad = sub.add_parser(
        "cad-asset", help="Inspect or export a CAD assembly without running physics"
    )
    cad.add_argument("directory", type=Path)
    cad.add_argument("--output", type=Path)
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
                from robophysics import make

                from .viewer import app_url

                env = make("drawer")
                result = {"workspace": str(workspace), "url": app_url(args.port),
                          "scene": "drawer", "dt": env.batch.world.dt}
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
                )
        elif args.command == "components":
            from .platform import get_registry

            result = get_registry().catalog()
            if args.kind:
                result["components"] = [
                    row for row in result["components"] if row["component"]["kind"] == args.kind
                ]
        elif args.command == "room":
            from dataclasses import asdict

            import roboassets as ra

            from .asset_room import from_environment

            if not hasattr(ra, "ENVIRONMENTS"):
                raise ValueError("Update RoboAssets with pip install -U '.[assets]'")
            if args.probe is None and (args.effort is not None or args.steps is not None):
                raise ValueError("--effort and --steps require --probe")
            if args.environment is None:
                if args.probe is not None or args.payload_kg is not None:
                    raise ValueError("Choose a RoboAssets environment first")
                result = {"environments": ra.ENVIRONMENTS}
            else:
                layout = from_environment(args.environment, payload_kg=args.payload_kg)
                if args.probe is not None:
                    if args.effort is None:
                        raise ValueError("Specify --effort for a joint probe")
                    result = layout.probe(
                        args.probe, effort=args.effort, steps=150 if args.steps is None else args.steps
                    )
                else:
                    result = {
                        "environment": layout.name,
                        "placements": len(layout.places),
                        "payload_kg": args.payload_kg,
                        "candidates": [asdict(task) for task in layout.tasks],
                    }
        elif args.command == "scene":
            from .bedroom_current_materials import resolve_domestic as resolve_room
            from .bedroom_current_materials import scene_summary
            from .current_rooms import current_room
            from .platform import Registry
            from .source_pillow_detail import source_pillow_profile_available

            if args.room == "laundry":
                from . import laundry_current
                from .current_rooms import current_laundry

                current_laundry(args.layout)
                if args.assets not in (None, "authored") or not laundry_current.available():
                    raise ValueError("The current laundry asset qualification is unavailable")
                scene = laundry_current.resolve_room()
                summary = laundry_current.scene_summary(scene)
            else:
                layout, assets = current_room(args.room, args.layout, args.assets)
                scene = resolve_room(
                    args.room,
                    toys=assets,
                    source_pillows=args.room == "living-room" and source_pillow_profile_available(),
                    layout=layout,
                )
                summary = scene_summary(scene)
            result = dict(summary, lock=scene.lock(), recording=False)
            if args.components:
                result["catalog"] = Registry([scene.provider()]).catalog()
            if args.output is not None:
                result["exported"] = str(scene.export(args.output))
            if args.render is not None:
                from .room_illumination import render_scene

                result["render"] = render_scene(
                    scene,
                    args.render,
                    camera=args.camera,
                    spp=args.samples,
                    width=args.width,
                    height=args.height,
                    denoise=not args.no_denoise,
                )
        elif args.command == "observe":
            from .room_observation_export import export_room

            result = export_room(
                args.room,
                args.output,
                width=args.width,
                height=args.height,
                samples=args.samples,
                denoise=args.denoise,
                cameras=args.cameras,
                illumination=args.illumination,
            )
        elif args.command == "cad-asset":
            from .cad_contacts import read_asset, resolve_asset

            asset = read_asset(args.directory)
            scene = resolve_asset(args.directory)
            result = dict(
                asset=asset["asset"],
                cad_sources=asset["cad_sources"],
                parts=len(asset["parts"]),
                links=[
                    {
                        k: link[k]
                        for k in ("name", "mass_kg", "center_of_mass_m", "inertia_kg_m2", "joint")
                    }
                    for link in asset["links"]
                ],
                scene_sha256=scene.lock()["scene_sha256"],
                physical_scope=asset["physics_scope"],
                recording=False,
            )
            if args.output is not None:
                result["exported"] = str(scene.export(args.output))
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
    except ModuleNotFoundError as error:
        if error.name == "roboassets":
            print("Install the optional room tools with pip install '.[assets]'", file=sys.stderr)
            return 2
        if error.name.split(".")[0] not in ("robogogogo", "robogogogo_sdk", "fastapi", "uvicorn", "PIL"):
            raise
        print("This command uses the optional app integration. Install '.[app]' from the checkout "
              "or use roboscenario physics --help for standalone simulation.", file=sys.stderr)
        return 2
    except (ValueError, TypeError, OSError, ImportError, KeyError) as error:
        print(f"roboscenario: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
