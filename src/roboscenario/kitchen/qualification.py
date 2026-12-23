"""Rescore matched kitchen traces against the other instructions at the same reset."""

from collections import Counter
from itertools import groupby
from pathlib import Path

import numpy as np

from ..room_rgbd_capture import local_file, sha256
from .batch import _check_groups, _read, name, validate_plan
from .outcomes import score
from .station import CHOICES, CUPS, LANDMARKS, Station


def _visual_check(folder, row):
    """Use identity masks for evaluation only. Verify both choices in the front view."""
    root = folder / "sensors"
    (trial,) = _read(local_file(root, "manifest.json"))["trials"]
    first = trial["frames"][0]
    if (
        first["observation_sha256"] != row["reset"]
        or sha256(local_file(root, "observations/" + first["file"])) != row["reset"]
        or trial["start_group"] != row["group"]
        or len(trial["frames"]) != row["pairs"] + 1
    ):
        raise ValueError("Changed initial observation, group or frame count")
    path = local_file(root, "evaluation/" + first["file"])
    if sha256(path) != first["evaluation_sha256"]:
        raise ValueError("Changed initial evaluation masks")
    with np.load(path, allow_pickle=False) as masks:
        image = masks["front_instance"]
    visible = {}
    for instance in (*CUPS, *LANDMARKS):
        ids = [value for key, value in trial["instances"].items() if key.startswith(instance + ".")]
        x = np.where(np.isin(image, ids))[1]
        if len(x) < 8:
            raise ValueError(f"Insufficient visibility at reset for {instance}")
        visible[instance] = x
    delta = visible[CUPS[0]].mean() - visible[CUPS[1]].mean()
    if abs(delta) < 8:
        raise ValueError("Ambiguous left and right cup positions")
    return "left" if delta < 0 else "right", min(map(len, visible.values()))


def _matched(root, spec):
    """Require each training trace to satisfy only its own instruction at the same reset."""
    from .dataset import eligible

    if not spec["train"]:
        raise ValueError("Qualification requires training starts")
    jobs = [row for row in spec["attempts"] if row["split"] == "train"]
    tasks = list(dict.fromkeys(row["task"] for row in jobs))
    rows = [r for r in eligible(root) if r["split"] == "train"]
    counts = Counter()
    wrong = pairs = 0
    conflicts = []
    starts = set()
    for seed, group in groupby(rows, key=lambda r: r["seed"]):
        stations = {goal: Station(seed, goal) for goal in tasks}
        for row in group:
            key = row["task"]
            folder = root / name(row)
            meta = _read(local_file(folder, "source/manifest.json"))
            trace = local_file(folder, "source/trace.npz")
            if (
                not row["pairs"]
                or not row.get("reset")
                or meta["sha256"] != row["sha256"]
                or sha256(trace) != row["sha256"]
                or meta["task"] != key
                or meta["instruction"] != stations[key].instruction
                or any(other.initial != meta["initial"] for other in stations.values())
            ):
                raise ValueError("Changed trace, instruction or initial state")
            with np.load(trace, allow_pickle=False) as saved:
                data = dict(saved)
            result = score(stations[key], data)
            if result != row["outcome"] or result != meta["outcome"]:
                raise ValueError("Stored and recomputed outcomes differ")
            counts[key] += 1
            pairs += row["pairs"]
            starts.add(row["start"])
            for goal, station in stations.items():
                if goal == key:
                    continue
                wrong += 1
                if score(station, data)["passed"]:
                    conflicts.append(dict(seed=seed, recorded=key, also_passed=goal))
    return dict(
        passed=len(rows) == len(jobs)
        and len(starts) == spec["train"]
        and wrong > 0
        and not conflicts,
        split="train",
        starts=len(starts),
        successes={k: counts[k] for k in tasks},
        episodes=len(rows),
        planned=len(jobs),
        pairs=pairs,
        alternate_goals_checked=wrong,
        false_positives=len(conflicts),
        conflicts=conflicts,
    )


def qualify(root):
    """Rescore the exact same trace against every development instruction.

    Run after the batch replay and sensor audit. Never use the reserved
    cup/beans combination or a held-out layout to qualify the collector.
    """
    from .storage import ROUTES

    root = Path(root)
    spec = _read(local_file(root, "plan.json"))
    validate_plan(spec)
    if spec.get("shelf") == "fruit_sort" or spec.get("storage", "").split("_")[0] in ROUTES:
        return _matched(root, spec)
    if not spec.get("paired") or (spec["train"], spec["validation"], spec["test"]) != (12, 0, 0):
        raise ValueError("Expected a paired qualification batch of 12 Home starts")
    report = _read(local_file(root, "index.json"))
    rows = report["attempts"]
    if report["errors"] or len(rows) != len(spec["attempts"]):
        raise ValueError("Finish batch replay and camera verification before qualification")
    for row, job in zip(rows, spec["attempts"], strict=True):
        if "error" in row or any(row[k] != v for k, v in job.items()):
            raise ValueError("Attempt does not match the frozen qualification plan")
    _check_groups(rows)
    counts = Counter()
    complete = wrong = false_positives = holds = weak = pairs = 0
    worst = 0.0
    orders = Counter()
    min_pixels = None
    resets = set()
    for seed, group in groupby(rows, key=lambda r: r["seed"]):
        tasks = {goal: Station(seed, goal) for goal in (*CHOICES, "cups_hold")}
        success = set()
        side = None
        for row in group:
            task = row["task"]
            folder = root / name(row)
            meta = _read(local_file(folder, "source/manifest.json"))
            trace = local_file(folder, "source/trace.npz")
            if (
                meta["initial"] != tasks[task].initial
                or meta["sha256"] != row["sha256"]
                or sha256(trace) != row["sha256"]
            ):
                raise ValueError("Changed trace or initial state")
            with np.load(trace, allow_pickle=False) as saved:
                data = dict(saved)
            result = score(tasks[task], data)
            if result != row["outcome"] or result != meta["outcome"]:
                raise ValueError("Stored and recomputed outcomes differ")
            if row["controller"] == "weak":
                weak += result["failure"] == "no_grasped_lift"
                continue
            if task == "cups_hold":
                holds += result["passed"]
                continue
            if not result["passed"]:
                continue
            if not row.get("reset") or not row["pairs"]:
                raise ValueError("Missing matched observations")
            side, pixels = _visual_check(folder, row)
            min_pixels = pixels if min_pixels is None else min(min_pixels, pixels)
            resets.add(row["reset"])
            success.add(task)
            counts[task] += 1
            pairs += row["pairs"]
            worst = max(worst, result["other_shift_m"])
            for alternative in CHOICES:
                if alternative != task:
                    wrong += 1
                    false_positives += score(tasks[alternative], data)["passed"]
        complete += len(success) == len(CHOICES)
        if side:
            orders[side] += 1
    passed = (
        all(counts[g] >= 10 for g in CHOICES)
        and complete >= 8
        and len(resets) == 12
        and orders["left"] == orders["right"] == 6
        and wrong > 0
        and not false_positives
        and holds == weak == 12
    )
    return dict(
        passed=passed,
        successes={g: counts[g] for g in CHOICES},
        complete_starts=complete,
        distinct_resets=len(resets),
        mug_side_in_front_view=dict(orders),
        min_reset_pixels=min_pixels,
        episodes=sum(counts.values()),
        pairs=pairs,
        holds_passed=holds,
        weak_grips_rejected=weak,
        alternate_goals_checked=wrong,
        false_positives=false_positives,
        maximum_other_motion_mm=1000 * worst,
    )
