"""Collect and replay RoboAssets kitchen demonstrations in RoboPhysics."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import BadZipFile

import numpy as np

from .. import HOME
from .counter import OBJECTS
from .fridge import SHELF_GOALS
from .station import TARGETS, TASKS
from .storage import PROFILES
from .trials import collect, replay


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario kitchen", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("tasks", help="List catalog kitchen instructions")
    run = sub.add_parser("collect", help="Record a new physical attempt")
    run.add_argument("path", type=Path)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--task", choices=TASKS, required=True)
    run.add_argument("--room", choices=[HOME], default=HOME)
    controls = run.add_mutually_exclusive_group()
    controls.add_argument("--control", choices=("weak", "stationary"))
    controls.add_argument("--efforts", type=Path, help="NumPy array of 250 Hz joint efforts")
    sub.add_parser("replay", help="Replay and rescore stored actions").add_argument(
        "path", type=Path
    )
    cam = sub.add_parser("capture", help="Replay and render front and wrist RGB-D")
    cam.add_argument("source", type=Path)
    cam.add_argument("output", type=Path)
    batch = sub.add_parser("batch", help="Run or recheck a split kitchen collection")
    batch.add_argument("path", type=Path)
    batch.add_argument(
        "--paired", action="store_true", help="Collect matched two-cup tasks and controls"
    )
    batch.add_argument(
        "--board", action="store_true", help="Collect cutting board placements and sequences"
    )
    batch.add_argument(
        "--shuttle",
        action="store_true",
        help="One ingredient on the coffee counter, one on the island",
    )
    batch.add_argument(
        "--stacked", action="store_true", help="Start with jar and tin stacked, bottom item first"
    )
    batch.add_argument(
        "--storage",
        choices=sorted(set(PROFILES.values())),
        help="Transfer between the island and a storage compartment",
    )
    batch.add_argument("--counter", action="store_true", help="Open counter with one or two items")
    batch.add_argument(
        "--island", action="store_true", help="Drive from the coffee counter to the kitchen island"
    )
    batch.add_argument(
        "--fridge", action="store_true", help="Fetch groceries from the fridge for the dining table"
    )
    batch.add_argument(
        "--shelf", choices=SHELF_GOALS, help="Select the refrigerator contents (default groceries)"
    )
    for command in (run, batch):
        command.add_argument(
            "--ingredients",
            nargs="+",
            choices=OBJECTS,
            help="One or two ingredients for the Home kitchen",
        )
    batch.add_argument(
        "--home-only",
        action="store_true",
        help="Keep the Home-only plan marker on train-only batches",
    )
    batch.add_argument("--first-seed", type=int, required=True)
    for flag in ("train", "workers"):
        batch.add_argument("--" + flag, type=int, default=1)
    for flag in ("validation", "test"):
        batch.add_argument("--" + flag, type=int)
    sub.add_parser(
        "hd", help="Render synchronized 1080p batch views from saved motion"
    ).add_argument("path", type=Path)
    sub.add_parser(
        "qualify",
        help="Rescore the two-cup pilot, multi-trip storage or fruit sorting against alternate goals",
    ).add_argument("path", type=Path)
    export = sub.add_parser(
        "export", help="Export verified batch successes as split NumPy episodes"
    )
    export.add_argument("path", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument(
        "--include-holds", action="store_true", help="Include stationary comparison episodes"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "qualify":
            from .qualification import qualify

            result = qualify(args.path)
        elif args.command == "hd":
            from .review import render_batch

            result = render_batch(args.path)
        elif args.command == "export":
            from .dataset import export as write_dataset

            result = write_dataset(args.path, args.output, include_holds=args.include_holds)
        elif args.command == "tasks":
            result = {key: TASKS[key] for key in TARGETS}
        elif args.command == "batch":
            from .batch import plan
            from .batch import run as batch_run

            extra_starts = 0 if args.ingredients else 1
            result = batch_run(
                args.path,
                plan(
                    args.first_seed,
                    args.train,
                    extra_starts if args.validation is None else args.validation,
                    extra_starts if args.test is None else args.test,
                    paired=args.paired,
                    home_only=args.home_only,
                    board=args.board,
                    bare=args.counter,
                    mobile=args.island,
                    shuttle=args.shuttle,
                    stacked=args.stacked,
                    storage=args.storage,
                    refrigerated=args.fridge,
                    shelf=args.shelf,
                    ingredients=args.ingredients,
                ),
                args.workers,
            )
        elif args.command == "capture":
            from .cameras import capture

            result = capture(args.source, args.output)
        else:
            if args.command == "replay":
                _, row, _ = replay(args.path)
            else:
                row = collect(
                    args.path,
                    seed=args.seed,
                    task=args.task,
                    ingredients=args.ingredients,
                    room=args.room,
                    controller="supplied" if args.efforts else args.control or "teacher",
                    efforts=np.load(args.efforts, allow_pickle=False) if args.efforts else None,
                )
            result = {
                key: row[key]
                for key in (
                    "room",
                    "robot",
                    "task",
                    "instruction",
                    "seed",
                    "controller",
                    "steps",
                    "outcome",
                )
            }
            result["verified"] = args.command == "replay"
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.command == "qualify" and not result["passed"]:
            return 1
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        RuntimeError,
        ImportError,
        BadZipFile,
        EOFError,
    ) as exc:
        print(f"roboscenario kitchen: {exc}", file=sys.stderr)
        return 2
    return 0
