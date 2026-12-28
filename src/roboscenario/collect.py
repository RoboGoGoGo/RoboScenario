"""Record consecutive pickup rounds with the same seeds and cameras as the viewer."""

import argparse
import json
from pathlib import Path
from secrets import randbits

from . import tasks, workspace_runs


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario collect", description=__doc__)
    parser.add_argument("--task", choices=[t.action for t in tasks.TASKS], default="lift")
    parser.add_argument("--rounds", type=int, default=1)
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
    for offset in range(args.rounds):
        seed = (args.seed + offset) % 2**32
        uid = tasks.record(collection, seed, demo=args.demo, action=args.task)
        row = workspace_runs.summary(collection, uid)
        if args.output and row["vla"]:
            with (args.output / f"{uid}.zip").open("xb") as stream:
                stream.write(workspace_runs.export(collection, uid, "vla"))
        print(json.dumps(row), flush=True)
    return 0
