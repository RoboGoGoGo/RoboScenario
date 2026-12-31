"""Collect diverse, reproducible kitchen pickups for the viewer."""

import argparse
import json
from pathlib import Path
from secrets import randbits

from . import tasks, workspace_runs
from .kitchen import extended
from .kitchen.ingredients import parse_pins, selection, target_specimens
from .kitchen.layout import NoWorktopError


def collection_seeds(
    first,
    rounds,
    action,
    *,
    fixed_object=False,
    object_key=None,
    specimen=None,
    fixed_kitchen=False,
):
    """Cover each set once per cycle, even when starting between shuffle blocks."""
    count = 1 if fixed_object or object_key is not None else len(tasks.shuffled_targets(action))
    layouts = 1 if fixed_kitchen else len(tasks.kitchen_templates(action))
    varieties = {}
    if action == "put_mug_in_sink":
        count = len(tasks.SINK_MUGS)
    size_count = 1 if fixed_kitchen else len(tasks.kitchen_sizes(action))
    kitchens, objects, sizes = set(), set(), set()
    seed = first
    for _ in range(rounds):
        if len(kitchens) == layouts:
            kitchens.clear()
        if len(objects) == count:
            objects.clear()
        if len(sizes) == size_count:
            sizes.clear()
        # Use the original seed for each accepted round so it can be replayed
        # independently of its position in the collection.
        for _ in range(2**32):
            trial = seed
            seed = (seed + 1) % 2**32
            room, size, target = tasks.draw_target(trial, action, object_key)
            item = tasks.sink_mug(trial) if action == "put_mug_in_sink" else target.key
            if room in kitchens or item in objects or size in sizes:
                continue
            if specimen is None and (choices := target_specimens(action, target.asset)):
                # A change of room can skip a seed. Keep a separate cycle
                # per target so the same fruit isn't picked twice in a batch.
                seen = varieties.setdefault(target.asset, set())
                if len(seen) == len(choices):
                    seen.clear()
                fruit = selection(action, target, trial, None)[target.asset]["key"]
                if fruit in seen:
                    continue
                seen.add(fruit)
            kitchens.add(room)
            objects.add(item)
            sizes.add(size)
            yield trial
            break
        else:
            raise ValueError("No unused kitchen, object and size combination")


def _publish(collection, uid, output):
    row = workspace_runs.summary(collection, uid)
    if output and row["vla"]:
        with (output / f"{uid}.zip").open("xb") as stream:
            stream.write(workspace_runs.export(collection, uid, "vla"))
    print(json.dumps(row), flush=True)
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario collect", description=__doc__)
    parser.add_argument(
        "--repeat-trial",
        metavar="ID",
        help="Record one saved task and seed in a new episode using the current kitchen generator",
    )
    parser.add_argument("--task", choices=[t.action for t in tasks.TASKS])
    parser.add_argument("--object", help="Keep one task target while varying the kitchen and size")
    parser.add_argument(
        "--kitchen",
        metavar="JSON",
        help="Keep a kitchen saved in RoboAssets Studio across all rounds",
    )
    parser.add_argument("--specimen", help="Exact fruit for a compatible --object, e.g. roma")
    parser.add_argument(
        "--swap",
        metavar="SLOT=MODEL",
        action="append",
        help="Use a compatible catalog model at one kitchen placement. Repeat for more items.",
    )
    parser.add_argument(
        "--produce",
        metavar="SLOT=KEY",
        action="append",
        help="Pin a kitchen placement across all rounds. Repeat for multiple slots.",
    )
    parser.add_argument("--rounds", type=int, help="Recordings per task (default 3)")
    parser.add_argument("--seed", type=int, help="First seed (default random)")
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
    default = (
        args.checkout / "runs/workspace"
        if args.checkout
        else Path.home() / ".local/share/roboscenario"
    )
    collection = (args.workspace or default).expanduser().resolve() / "pickups"
    if args.repeat_trial is not None:
        setup = ("task", "object", "kitchen", "specimen", "swap", "produce", "seed", "rounds")
        if any(getattr(args, name) is not None for name in setup):
            parser.error(
                "--repeat-trial supplies the task, target, kitchen options and one exact seed"
            )
        try:
            if args.output:
                if args.output.resolve().is_relative_to(collection / "episodes"):
                    parser.error("Choose an output outside the episode directory")
                args.output.mkdir(parents=True, exist_ok=True)
            uid = workspace_runs.repeat_trial(collection, args.repeat_trial, demo=args.demo)
            row = _publish(collection, uid, args.output)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            parser.error(str(exc))
        return 0 if row["vla"] else 1
    args.task = args.task or "lift"
    args.seed = randbits(32) if args.seed is None else args.seed
    args.rounds = 3 if args.rounds is None else args.rounds
    if args.specimen is not None and not args.object:
        parser.error("--specimen requires --object")
    options = {}
    try:
        if args.kitchen:
            options["kitchen"] = tasks.read_recipe(args.kitchen)
        if args.specimen is not None:
            options["specimen"] = args.specimen
        if args.produce:
            options["produce"] = parse_pins(args.produce)
        if args.swap:
            options["swaps"] = parse_pins(args.swap, "--swap")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.object is not None:
        task = next(t for t in tasks.TASKS if t.action == args.task)
        if args.object not in {t.key for t in task.targets}:
            parser.error(f"Unknown object for {args.task}: {args.object}")
    if args.rounds < 1 or not 0 <= args.seed < 2**32:
        parser.error("Expected a positive round count and a uint32 seed")
    if options or args.object in extended.LIFTS:
        try:
            tasks.shuffle(args.seed, args.task, object_key=args.object, **options)
        except ValueError as exc:
            parser.error(str(exc))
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
        args.seed,
        attempts,
        args.task,
        object_key=args.object,
        specimen=args.specimen,
        fixed_kitchen=bool(args.kitchen),
    ):
        try:
            uid = tasks.record(
                collection,
                seed,
                demo=args.demo,
                action=args.task,
                object_key=args.object,
                **options,
            )
        except NoWorktopError:
            if not limited:
                raise
            continue
        _publish(collection, uid, args.output)
        collected += 1
        if collected == args.rounds:
            return 0
    raise NoWorktopError(f"Found only {collected} usable layouts in {attempts} kitchens")
