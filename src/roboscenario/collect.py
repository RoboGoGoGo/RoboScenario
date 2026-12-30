"""Collect diverse, reproducible kitchen pickups for the viewer."""

import argparse
import json
from pathlib import Path
from secrets import randbits

from . import tasks, workspace_runs
from .kitchen.layout import NoWorktopError


def collection_seeds(first, rounds, action, *, fixed_object=False):
    """Cover each set once per cycle, even when starting between shuffle blocks."""
    count = 1 if fixed_object else len(tasks.shuffled_targets(action))
    if action == "put_mug_in_sink":
        count = len(tasks.SINK_MUGS)
    size_count = len(tasks.kitchen_sizes(action))
    kitchens, objects, sizes = set(), set(), set()
    seed = first
    for _ in range(rounds):
        if len(kitchens) == len(tasks.KITCHENS):
            kitchens.clear()
        if len(objects) == count:
            objects.clear()
        if len(sizes) == size_count:
            sizes.clear()
        # Use the original seed for each accepted round so it can be replayed
        # independently of its position in the collection.
        for _ in range(2**32):
            row = tasks.shuffle(seed, action)
            size = row["design"]["recipe"]["size"]
            item = tasks.sink_mug(seed) if action == "put_mug_in_sink" else row["object"]
            if row["scene"] not in kitchens and item not in objects and size not in sizes:
                kitchens.add(row["scene"])
                objects.add(item)
                sizes.add(size)
                yield seed
                seed = (seed + 1) % 2**32
                break
            seed = (seed + 1) % 2**32
        else:
            raise ValueError("No unused kitchen, object and size combination")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario collect", description=__doc__)
    parser.add_argument("--task", choices=[t.action for t in tasks.TASKS], default="lift")
    parser.add_argument("--object", help="Keep one task target while varying the kitchen and size")
    parser.add_argument("--rounds", type=int, default=3, help="Recordings per task (default 3)")
    parser.add_argument(
        "--seed", type=int, default=randbits(32), help="First seed (default random)"
    )
    parser.add_argument(
        "--demo",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Render the four 1080p views and gallery preview (default on)",
    )
    parser.add_argument("--workspace", type=Path, help="Use a custom viewer workspace")
    parser.add_argument("--output", type=Path, help="Write one VLA ZIP per eligible recording")
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.object is not None:
        task = next(t for t in tasks.TASKS if t.action == args.task)
        if args.object not in {t.key for t in task.targets}:
            parser.error(f"Unknown object for {args.task}: {args.object}")
    if args.rounds < 1 or not 0 <= args.seed < 2**32:
        parser.error("Expected a positive round count and a uint32 seed")
    default = (
        args.checkout / "runs/workspace"
        if args.checkout
        else Path.home() / ".local/share/roboscenario"
    )
    collection = (args.workspace or default).expanduser().resolve() / "pickups"
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    # A furnished counter can be full on both sides of the range. Allow one
    # kitchen cycle per requested recording without clearing those supplies.
    limited = args.task in (
        *tasks.OPERATIONS,
        *tasks.HANDLING,
        *tasks.ROUTES,
        "lift",
        "put",
        tasks.PLACE_LID_ON_COUNTER.action,
        "replace_lid",
        "uncover_to_trivet",
        "stock_refrigerator",
        "retrieve_bottle",
        "store_cup",
        "retrieve_cup",
        "unload_microwave",
        "load_dishwasher",
        "unload_dishwasher",
        "load_microwave",
        "remove_oven_pan",
        "retrieve_peeler",
        "clear_two_mugs",
        *tasks.TRANSFERS,
        *tasks.COUNTER_SERVICE,
        *tasks.FREEZER_TASKS,
    )
    attempts = args.rounds * len(tasks.KITCHENS) if limited else args.rounds
    collected = 0
    for seed in collection_seeds(
        args.seed, attempts, args.task, fixed_object=args.object is not None
    ):
        try:
            uid = tasks.record(
                collection, seed, demo=args.demo, action=args.task, object_key=args.object
            )
        except NoWorktopError:
            if not limited:
                raise
            continue
        row = workspace_runs.summary(collection, uid)
        if args.output and row["vla"]:
            with (args.output / f"{uid}.zip").open("xb") as stream:
                stream.write(workspace_runs.export(collection, uid, "vla"))
        print(json.dumps(row), flush=True)
        collected += 1
        if collected == args.rounds:
            return 0
    raise NoWorktopError(f"Found only {collected} usable layouts in {attempts} kitchens")
