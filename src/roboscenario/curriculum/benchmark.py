"""Plan matched experiments and report observed outcomes without training a policy."""

import random
from math import sqrt

from .scene import digest
from .tasks import score


def plan(packages, selection, checkpoint, steps, seeds):
    if not checkpoint or type(steps) is not int or steps <= 0 or len(set(seeds)) < 2:
        raise ValueError("Supply a checkpoint, positive action budget and multiple seeds")
    if selection.get("diagnostic"):
        raise ValueError("Diagnostics cannot supply training feedback")
    pools = {"heldout": [], "development": [], "train": []}
    owners = {}
    for package in packages:
        scene = package["scene"]
        split = scene["split"]
        for key in [scene["room"], *scene["layers"]]:
            if owners.setdefault(key, split) != split:
                raise ValueError("Source overlap across splits")
        for task in package["tasks"]:
            if task["split"] != split or task["scene"] != digest(scene):
                raise ValueError("Scene mismatch")
            pools[split].append(task)
    adaptive = [entry["task"] for entry in selection["curriculum"]]
    uniform = pools["train"]
    reserved = pools["heldout"]
    if not uniform or not adaptive or not reserved:
        raise ValueError("Need training, feedback and reserved cases")
    development = {t["scene"] for t in pools["development"]}
    if any(t["scene"] not in development or t["split"] != "development" for t in adaptive):
        raise ValueError("Invalid curriculum source")
    if {t["seed"] for t in uniform + adaptive + pools["development"]} & {
        t["seed"] for t in reserved
    }:
        raise ValueError("Reserved seed reused")
    # Both arms retain the same training pool. Feedback weights only development cases.
    baseline = uniform + pools["development"]
    return [
        dict(
            arm=name,
            seed=seed,
            checkpoint=checkpoint,
            steps=steps,
            sampling_pool=random.Random(seed).sample(pool, len(pool)),
            evaluate=[t["id"] for t in reserved],
        )
        for seed in seeds
        for name, pool in [("uniform", baseline), ("feedback", uniform + adaptive)]
    ]


def report(tasks, episodes):
    by_id = {t["id"]: t for t in tasks}
    rows = {}
    seen = set()
    coverage = {}
    for episode in episodes:
        if episode.get("controller") in ("synthetic-regression", "direct-drive-diagnostic"):
            raise ValueError("Diagnostics cannot supply policy results")
        task = by_id[episode["task_id"]]
        identity = (episode["arm"], episode["seed"], task["id"])
        if identity in seen:
            raise ValueError("Duplicate trial")
        seen.add(identity)
        coverage.setdefault(episode["arm"], set()).add(identity[1:])
        outcome = score(task, episode)
        key = (episode["arm"], task["split"], task["room"], task["skill"], task["level"])
        row = rows.setdefault(key, dict(success=0, failure=0, invalid=0, steps=0))
        row[outcome["status"]] += 1
        row["steps"] += max(0, len(episode.get("frames", [])) - 1)
    if len({frozenset(cases) for cases in coverage.values()}) > 1:
        raise ValueError(
            "Comparison arms must cover identical tasks and seeds. Record failed runs as invalid."
        )
    results = []
    for (arm, split, room, skill, level), row in sorted(rows.items()):
        n = row["success"] + row["failure"]
        if n:
            p = row["success"] / n
            z = 1.96
            half = z * sqrt(n * p * (1 - p) + z * z / 4)
            row["wilson95"] = [(n * p + z * z / 2 + sign * half) / (n + z * z) for sign in (-1, 1)]
        results.append(
            dict(arm=arm, split=split, room=room, skill=skill, level=level, valid=n, **row)
        )
    return results
