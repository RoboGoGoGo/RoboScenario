"""Run or inspect the frozen 131-command multi-trip kitchen collection."""

import argparse
import json
from collections import Counter
from pathlib import Path

from . import batch, dataset, storage


def setups():
    # Keep launched collections resumable as the regular task catalog grows.
    for shelf in ("fruit_bowl", "salad_bowl", "breakfast_table"):
        yield shelf, dict(refrigerated=True, shelf=shelf)
    # Cover all routes once before repeating them with the second grocery pair.
    for pair in storage.PAIRS:
        for route in sorted(set(storage.PROFILES.values())):
            if route.split("_")[0] in storage.ROUTES:
                yield "-".join((route, *pair)), dict(storage=route, ingredients=pair)


def plans(prefix, first_seed, train, validation, test):
    for key, setup in setups():
        root = prefix.with_name(prefix.name + "-" + key)
        yield root, batch.plan(first_seed, train, validation, test, **setup)


def status(root, spec):
    """Only count camera recordings after batch verification and atomic publication."""
    plan = root / "plan.json"
    export = root.with_name(root.name + "-pairs")
    report = root / "index.json"
    if not plan.exists():
        if export.exists():
            raise ValueError(f"Export without a plan at {export}")
        return "queued", 0, 0
    if batch._read(plan) != spec:
        raise ValueError(f"Changed plan at {root}. Choose a new prefix.")
    if not report.exists():
        recorded = sum(
            (root / batch.name(row) / "sensors/manifest.json").is_file() for row in spec["attempts"]
        )
        return "incomplete", recorded, 0
    results = batch._read(report)
    if results["errors"]:
        return "error", results["examples"], 0
    rows = list(dataset.eligible(root))
    if not rows:
        return "failed", 0, 0
    if not export.exists():
        return "verified", len(rows), 0
    entries = batch._read(export / "manifest.json")["episodes"]
    for row, episode in zip(rows, entries, strict=True):
        if (
            row["sha256"] != episode["source_sha256"]
            or row["split"] != episode["split"]
            or not (export / episode["file"]).is_file()
        ):
            raise ValueError(f"Export disagrees with {root}")
    return "exported", len(rows), len(entries)


def parameters(args):
    # A read-only query can recover the split from a published plan. Starting
    # or resuming a collection still requires the original arguments.
    defaults = dict(first_seed=6200, train=1, validation=0, test=0)
    if args.status:
        for key, _ in setups():
            path = args.prefix.with_name(args.prefix.name + "-" + key) / "plan.json"
            if path.is_file():
                saved = batch._read(path)
                batch.validate_plan(saved)
                defaults = {key: saved[key] for key in defaults}
                break
    return {
        key: value if getattr(args, key) is None else getattr(args, key)
        for key, value in defaults.items()
    }


def progress(root, spec, stage, counts, failures):
    """Separate completed physics failures and integrity errors from pending jobs."""
    report = root / "index.json"
    if stage in ("verified", "exported", "error", "failed"):
        rows = batch._read(report)["attempts"]
    else:
        rows = []
        for job in spec["attempts"]:
            folder = root / batch.name(job)
            manifest = folder / "source/manifest.json"
            row = batch._read(manifest) if manifest.is_file() else None
            if (
                row
                and row["outcome"]["passed"]
                and not (folder / "sensors/manifest.json").is_file()
            ):
                raise ValueError(f"Missing cameras for a published attempt at {folder}")
            rows.append(row)
    for job, row in zip(spec["attempts"], rows, strict=True):
        count = counts[job["split"]]
        count["planned"] += 1
        if row is None:
            continue
        if "error" in row:
            count["errors"] += 1
        elif row["outcome"]["passed"]:
            count["verified"] += 1
            if stage == "exported":
                count["exported"] += 1
        else:
            count["failed"] += 1
            failures[row["outcome"]["failure"]] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--first-seed", type=int)
    parser.add_argument("--train", type=int)
    parser.add_argument("--validation", type=int)
    parser.add_argument("--test", type=int)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    jobs = list(plans(args.prefix, **parameters(args)))
    total = sum(len(spec["attempts"]) for _, spec in jobs)
    if args.workers < 1:
        parser.error("Choose at least one worker")
    print(f"{len(jobs)} batches, {total} attempts", flush=True)
    for root, spec in jobs:
        status(root, spec)
    exported = recorded = 0
    errors = []
    counts = {
        split: Counter(planned=0, verified=0, exported=0, failed=0, errors=0)
        for split in ("train", "validation", "test")
    }
    failures = Counter()
    for root, spec in jobs:
        stage, count, done = status(root, spec)
        if not args.status and stage not in ("exported", "failed"):
            print("Collecting", root, flush=True)
            if stage != "verified":
                try:
                    batch.run(root, spec, args.workers)
                except ValueError:
                    if status(root, spec)[0] != "error":
                        raise
            stage, count, done = status(root, spec)
            if stage == "verified":
                dataset.export(root, root.with_name(root.name + "-pairs"))
                stage, count, done = status(root, spec)
        if stage in ("failed", "error"):
            errors.append(str(root))
        progress(root, spec, stage, counts, failures)
        print(root.name, stage, count, "/", len(spec["attempts"]), flush=True)
        recorded += count
        exported += done
    print(
        json.dumps(
            dict(
                planned=total,
                recorded=recorded,
                exported=exported,
                errors=errors,
                splits=counts,
                failure_reasons=failures,
            )
        )
    )
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
