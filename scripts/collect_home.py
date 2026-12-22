"""Resumable, bounded Home kitchen collection with matched train and evaluation starts."""

import argparse
import json
from pathlib import Path

from roboscenario.kitchen import batch, counter, dataset, fridge, pantry, shuttle
from roboscenario.kitchen.station import BOARD_SETS


def setups():
    for label, pairs, flag in (
        ("bowl", counter.FOOD_SETS, None),
        ("counter", counter.SETS, "bare"),
        ("board", BOARD_SETS, "board"),
        ("stacked", pantry.PAIRS, "stacked"),
        ("island", counter.FOOD_SETS, "mobile"),
        ("shuttle", shuttle.PAIRS, "shuttle"),
    ):
        for items in pairs:
            yield (
                "-".join((label, *items)),
                dict(ingredients=items, **({flag: True} if flag else {})),
            )
    for shelf in fridge.SHELVES:
        yield "fridge-" + shelf, dict(refrigerated=True, shelf=shelf)
    yield "cups", dict(paired=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--first-seed", type=int, default=4100)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    errors = []
    splits = {}
    total = 0
    done = 0
    for key, opts in setups():
        root = args.prefix.with_name(args.prefix.name + "-" + key)
        spec = batch.plan(args.first_seed, 8, 1, 1, home_only=True, **opts)
        output = root.with_name(root.name + "-pairs")
        manifest = output / "manifest.json"
        if (root / "plan.json").exists() and batch._read(root / "plan.json") != spec:
            raise ValueError(f"Different plan in {root}")
        total += sum(
            r["controller"] == "teacher" and r["task"] != "cups_hold" for r in spec["attempts"]
        )
        if not manifest.exists() and not args.status:
            print("Collecting", root, flush=True)
            try:
                if not (root / "index.json").exists() or batch._read(root / "index.json")["errors"]:
                    batch.run(root, spec, args.workers)
                dataset.export(root, output)
            except (ValueError, OSError) as exc:
                print(root, exc, flush=True)
                errors.append(key)
                continue
        if not manifest.exists():
            if root.exists():
                print(
                    root,
                    "recordings",
                    sum((root / batch.name(r)).is_dir() for r in spec["attempts"]),
                    "/",
                    len(spec["attempts"]),
                )
            continue
        rows = list(dataset.eligible(root, include_holds=False))
        episodes = batch._read(manifest)["episodes"]
        for row, e in zip(rows, episodes, strict=True):
            if (
                row["sha256"] != e["source_sha256"]
                or row["split"] != e["split"]
                or not (output / e["file"]).is_file()
            ):
                raise ValueError(f"Export disagrees with {root}")
            for field in ("start", "group", "reset"):
                if splits.setdefault((field, row[field]), row["split"]) != row["split"]:
                    raise ValueError(f"Shared {field} between splits in {root}")
        done += len(rows)
        print(root, len(rows), "exported", flush=True)
    print(json.dumps(dict(planned=total, exported=done, errors=errors)), flush=True)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
