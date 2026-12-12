"""Generate, inspect, score and adapt RoboScenario tasks."""

import argparse
import json
from pathlib import Path

from .benchmark import plan, report
from .replay import reference
from .scene import inventory, mapping_evidence
from .tasks import feedback, generate, score


def read(path):
    return json.loads(Path(path).read_text())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    proxy = commands.add_parser("draft")
    proxy.add_argument("spec")
    build = commands.add_parser("build")
    build.add_argument("usd")
    build.add_argument("--room", required=True)
    build.add_argument("--split", required=True, choices=["train", "development", "heldout"])
    build.add_argument("--robot", required=True)
    build.add_argument("--notes")
    build.add_argument("--seed", type=int, default=0)
    build.add_argument("--level", type=int, default=0)
    evidence = commands.add_parser("views")
    evidence.add_argument("package")
    evidence.add_argument("capture")
    fixture = commands.add_parser("fixture", help="Synthetic scoring check only")
    fixture.add_argument("package")
    fixture.add_argument("item")
    fixture.add_argument(
        "case", choices=["valid", "wrong", "held", "outside", "error", "timeout", "closed"]
    )
    replay = commands.add_parser("score")
    replay.add_argument("package")
    replay.add_argument("episode")
    adapt = commands.add_parser("next")
    adapt.add_argument("packages", nargs="+")
    adapt.add_argument("--episodes", required=True, nargs="+")
    compare = commands.add_parser("plan")
    compare.add_argument("packages", nargs="+")
    compare.add_argument("--selection", required=True)
    compare.add_argument("--checkpoint", required=True)
    compare.add_argument("--steps", type=int, required=True)
    compare.add_argument("--seeds", nargs="+", type=int, required=True)
    summary = commands.add_parser("report")
    summary.add_argument("packages", nargs="+")
    summary.add_argument("--episodes", required=True, nargs="+")
    for cmd in commands.choices.values():
        cmd.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "draft":
        from .stage import draft

        if not args.output:
            parser.error("draft needs -o FILE.usda")
        return draft(read(args.spec), args.output)
    if args.command == "build":
        scene = inventory(args.usd, args.room, args.split, read(args.notes) if args.notes else None)
        result = generate(scene, read(args.robot), args.seed, args.level)
    elif args.command == "views":
        result = mapping_evidence(read(args.package)["scene"], args.capture)
    elif args.command == "fixture":
        pkg = read(args.package)
        (task,) = [
            t
            for t in pkg["tasks"]
            if t["skill"] == "transfer"
            and pkg["scene"]["objects"][t["roles"]["item"]]["label"] == args.item
        ]
        result = reference(task, args.case)
    elif args.command == "score":
        ep = read(args.episode)
        tasks = {t["id"]: t for t in read(args.package)["tasks"]}
        result = score(tasks[ep["task_id"]], ep)
    elif args.command == "plan":
        result = plan(
            list(map(read, args.packages)),
            read(args.selection),
            args.checkpoint,
            args.steps,
            args.seeds,
        )
    elif args.command == "report":
        result = report(
            [t for pkg in map(read, args.packages) for t in pkg["tasks"]],
            list(map(read, args.episodes)),
        )
    else:
        result = feedback(list(map(read, args.packages)), list(map(read, args.episodes)))
    data = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    if args.output:
        args.output.write_text(data + "\n")
    else:
        print(data)


if __name__ == "__main__":
    main()
