"""Freeze layout and goal splits before running resumable, independently replayed trials."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

from .cameras import capture
from .station import COLORS, TASKS
from .trials import collect, replay


def plan(first_seed, train, validation, test):
    if (
        any(type(x) is not int or x < 1 for x in (train, validation, test))
        or type(first_seed) is not int
        or not 0 <= first_seed <= 2**32 - train - validation - test
    ):
        raise ValueError("Choose valid layout counts for three nonempty splits and uint32 seeds")
    rows = []
    seed = first_seed
    for split, count in (("train", train), ("validation", validation), ("test", test)):
        for _ in range(count):
            for task, text in TASKS.items():
                for item in COLORS if "{item}" in text else ("red",):
                    reserved = item == "green" and task in ("stow", "store")
                    if reserved and split != "test":
                        continue
                    rows.append(
                        dict(
                            split=split,
                            seed=seed,
                            task=task,
                            item=item,
                            controller="teacher",
                            reserved=reserved,
                        )
                    )
            for task, controller in (("pack", "weak"), ("open", "stationary")):
                rows.append(
                    dict(
                        split=split,
                        seed=seed,
                        task=task,
                        item="red",
                        controller=controller,
                        reserved=False,
                    )
                )
            seed += 1
    return dict(
        format="roboscenario.kitchen-plan/1",
        first_seed=first_seed,
        train=train,
        validation=validation,
        test=test,
        attempts=rows,
    )


def name(row):
    return "{seed}-{task}-{item}-{controller}".format(**row)


def _read(path):
    return json.loads(path.read_bytes())


def _verify(folder, row):
    from ..sensor_capture import audit

    source = folder / "source"
    sensors = folder / "sensors"
    info = _read(source / "manifest.json")
    if any(info[key] != row[key] for key in ("seed", "task", "item", "controller")):
        raise ValueError("Wrong trial at planned location")
    if row["controller"] == "teacher" and info["outcome"]["passed"]:
        audit(source, sensors)
        (trial,) = _read(sensors / "manifest.json")["trials"]
        pairs = len(trial["frames"]) - 1
        group = trial["start_group"]
    else:
        replay(source)
        pairs = 0
        group = None
    initial = sha256(json.dumps(info["initial"], sort_keys=True).encode()).hexdigest()
    return dict(
        **row,
        outcome=info["outcome"],
        start=initial,
        group=group,
        pairs=pairs,
        sha256=info["sha256"],
    )


def _attempt(job):
    root, row = job
    folder = root / name(row)
    try:
        if folder.exists():
            return _verify(folder, row)
        # Keep interrupted attempts outside the accepted set for diagnosis.
        path = Path(mkdtemp(dir=root, prefix=".trial-" + name(row) + "-"))
        spec = {key: row[key] for key in ("seed", "task", "item", "controller")}
        info = collect(path / "source", **spec)
        if row["controller"] == "teacher" and info["outcome"]["passed"]:
            capture(path / "source", path / "sensors")
        result = _verify(path, row)
        path.rename(folder)
        return result
    except Exception as exc:
        # Keep simulator and integrity errors distinct from completed physical failures.
        return dict(**row, error=f"{type(exc).__name__}: {exc}")


def _check_groups(rows):
    seen = {}
    for row in rows:
        for key in ("start", "group"):
            value = row.get(key)
            if value and seen.setdefault(value, row["split"]) != row["split"]:
                raise ValueError("Matched kitchen start across splits")


def run(root, protocol, workers):
    root = Path(root)
    if workers < 1:
        raise ValueError("Choose at least one worker")
    root.mkdir(parents=True, exist_ok=True)
    spec = root / "plan.json"
    if spec.exists():
        if _read(spec) != protocol:
            raise ValueError("Choose a fresh directory for a changed kitchen plan")
    else:
        if any(root.iterdir()):
            raise ValueError("Choose an empty or matching kitchen directory")
        spec.write_text(json.dumps(protocol, indent=2) + "\n")
    rows = []
    jobs = ((root, row) for row in protocol["attempts"])
    with ProcessPoolExecutor(workers) as pool:
        for row in pool.map(_attempt, jobs):
            rows.append(row)
            print(name(row), row.get("error") or row["outcome"]["failure"] or "pass", flush=True)
    _check_groups(rows)
    report = dict(
        attempts=rows,
        errors=sum("error" in r for r in rows),
        examples=sum(bool(r.get("pairs")) for r in rows),
        pairs=sum(r.get("pairs", 0) for r in rows),
    )
    temp = root / "index.tmp"
    temp.write_text(json.dumps(report, indent=2) + "\n")
    os.replace(temp, root / "index.json")
    if report["errors"]:
        raise ValueError(f"Inspect {report['errors']} errors in {root}/index.json before export")
    return {k: v for k, v in report.items() if k != "attempts"}
