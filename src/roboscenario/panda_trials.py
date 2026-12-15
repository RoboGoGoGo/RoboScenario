"""Matched starts, parallel archive collection and exact replay for Panda trials."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .panda_physics import atomic_json, digest


def record(obs, trace, case, instruction, control, metrics, path, expected):
    start = hashlib.sha256()
    for key in sorted(obs.keys() | {"rgb", "depth", "instance"}):
        start.update(trace[key][0].tobytes())
    if expected is None:
        np.savez_compressed(path, **trace)
    else:
        if digest(path) != expected["sha256"]:
            raise ValueError("Archive checksum changed")
        with np.load(path, allow_pickle=False) as old:
            if set(old.files) != set(trace):
                raise ValueError("Channel set changed")
            for k, array in trace.items():
                np.testing.assert_array_equal(array, old[k], err_msg=k)
    return {
        "instruction": instruction,
        "split": case["split"],
        "start": start.hexdigest(),
        "control": control,
        "metrics": metrics,
        "sha256": digest(path),
        "status": "success" if metrics["success"] else "failure",
    }


def arguments(description, source, seed, argv):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(source, type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=seed)
    parser.add_argument("--train", type=int, default=2)
    parser.add_argument("--test", type=int, default=2)
    parser.add_argument("--hz", type=int, choices=(500, 1000, 2000), default=500)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("Expected positive workers")
    return args


def collect(args, config, commands, assets, trial):
    cases = config["cases"]
    path = args.output / "manifest.json"
    records = {}
    if args.verify:
        previous = json.loads(path.read_text())
        if previous["config"] != config:
            raise ValueError("Changed configuration or asset")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        atomic_json(path, {"config": config, "episodes": records})
    starts = {}
    errors = 0
    with ProcessPoolExecutor(
        min(args.workers, len(cases) * len(commands)), mp_context=get_context("spawn")
    ) as pool:
        pending = {}
        for case in cases:
            for mode in commands:
                name = f"{case['seed']}-{mode}"
                archive = args.output / (name + ".npz")
                expected = previous["episodes"][name] if args.verify else None
                pending[name] = pool.submit(trial, (assets, case, mode, args.hz, archive, expected))
        for key, future in pending.items():
            try:
                row = future.result()
                layout = key.split("-")[0]
                if starts.setdefault(layout, row["start"]) != row["start"]:
                    raise ValueError("Mismatched initial conditions")
            except Exception as exc:
                if args.verify:
                    raise
                row = {"status": "error", "error": str(exc)}
                errors += 1
            records[key] = row
            if not args.verify:
                atomic_json(path, {"config": config, "episodes": records})
    if len(set(starts.values())) != len(cases):
        raise ValueError("Invalid inputs or start groups")
    if args.verify and records != previous["episodes"]:
        raise ValueError("Trial outcome or schedule changed")
    print(
        json.dumps(
            {
                mode: sum(
                    row["status"] == "success"
                    for key, row in records.items()
                    if key.endswith("-" + mode)
                )
                for mode in commands
            }
            | {"layouts": len(cases), "errors": errors}
        )
    )
    return int(errors > 0)
