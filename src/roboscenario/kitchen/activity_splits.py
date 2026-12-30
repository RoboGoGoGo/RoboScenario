"""Derive evaluation indices from saved kitchen trios without reading video or changing the dataset."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

FOLDS = frozenset(range(3))


def _balance(pairs, tasks):
    """Assign a different fold to every example of a task, balancing each layout.

    Each recording connects a task to a layout. Divide each layout into groups
    of three. Using every fold once in each full group and at most once in the
    remainder gives a difference of at most one recording per layout.
    """
    used = defaultdict(dict)
    counts = defaultdict(int)
    for task, layout in sorted(pairs):
        group = layout, counts[layout] // 3
        counts[layout] += 1
        left = FOLDS - used[task].keys()
        right = FOLDS - used[group].keys()
        if left & right:
            fold = min(left & right)
        else:
            # Exchange two folds along the alternating path from the task.
            # The layout group cannot be on that path. It is on the opposite
            # side of the graph and lacks the first fold on the path.
            a, fold = min(left), min(right)
            swap = {a: fold, fold: a}
            node = task
            take = fold
            while node is not None:
                edges = used[node]
                used[node] = {swap.get(k, k): v for k, v in edges.items()}
                node, take = edges.get(take), swap[take]
        used[task][fold] = group
        used[group][fold] = task

    result = [[] for _ in FOLDS]
    for task in sorted(tasks):
        for fold, (layout, _) in used[task].items():
            result[fold].append(pairs[task, layout])
    return result


def build(episodes, by="task"):
    """Return train and evaluation indices in the supplied LeRobot episode order."""
    pairs = {}
    layouts = defaultdict(list)
    order = []
    starts = set()
    frames = []
    for i, ep in enumerate(episodes):
        src = ep["source"]
        name, layout = src["task"], src["scene"]
        if ep["episode_index"] != i or type(ep["frames"]) is not int or ep["frames"] <= 0:
            raise ValueError("Expected consecutive episodes with positive frame counts")
        if not all(
            isinstance(v, str) and v for v in (src["trial"], src["start_group"], name, layout)
        ):
            raise ValueError("Each episode needs a trial, start group, task and layout")
        if src["start_group"] in starts:
            raise ValueError("Repeated start group in kitchen trios")
        if (name, layout) in pairs:
            raise ValueError(f"Repeated layout for task {name}")
        starts.add(src["start_group"])
        order.append(src["trial"])
        pairs[name, layout] = i
        layouts[layout].append(i)
        frames.append(ep["frames"])
    tasks = Counter(task for task, _ in pairs)
    if set(tasks.values()) != {3}:
        raise ValueError("Expected three recordings per kitchen activity")
    if len(set(order)) != len(order):
        raise ValueError("Duplicate trial in kitchen trios")

    if by == "task":
        groups = [(dict(fold=k), test) for k, test in enumerate(_balance(pairs, tasks))]
    elif by == "layout":
        groups = [(dict(held_out_layout=key), layouts[key]) for key in sorted(layouts)]
    else:
        raise ValueError("Select task or layout")
    all_indices = set(range(len(order)))
    splits = []
    for key, evaluation in groups:
        train = sorted(all_indices.difference(evaluation))
        splits.append(
            dict(
                **key,
                training_episode_indices=train,
                evaluation_episode_indices=sorted(evaluation),
                training_intervals=sum(frames[i] for i in train),
                evaluation_intervals=sum(frames[i] for i in evaluation),
            )
        )
    return dict(episode_order=order, splits=splits)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="Local LeRobot v3 root with one trio per task")
    p.add_argument(
        "--by",
        choices=("task", "layout"),
        default="task",
        help="Hold out one example of each task or one whole layout at a time",
    )
    p.add_argument("--output", type=Path, required=True, help="New JSON file for episode indices")
    args = p.parse_args(argv)
    try:
        meta = args.root / "meta"
        info = json.loads((meta / "info.json").read_text())
        episodes = json.loads((meta / "roboscenario.json").read_text())["episodes"]
        if (
            info["codebase_version"] != "v3.0"
            or info["total_episodes"] != len(episodes)
            or info["total_frames"] != sum(ep["frames"] for ep in episodes)
        ):
            raise ValueError("LeRobot metadata and recording counts disagree")
        result = build(episodes, args.by)
        with args.output.open("x") as f:
            json.dump(result, f, separators=(",", ":"))
            f.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
