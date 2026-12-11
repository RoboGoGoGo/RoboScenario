"""Construct equal-size training corpora with identical actions and selected material swaps."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_data import collect_training


def verified(root):
    paths, summary = collect_training([root])
    native = json.loads((root/"summary.json").read_text())
    rows = {(row["group"],row["seed"]):row for row in native["episodes"]}
    actual = {(row["group"],row["seed"]):(path, row) for path,row in zip(paths,summary["kept"],strict=True)}
    return rows, actual


def materialize(source, rows, directory):
    directory.mkdir()
    plan = json.loads((source/"plan.json").read_text())
    (directory/"plan.json").hardlink_to(source/"plan.json")
    episodes = []
    for path,row in rows:
        (directory/path.name).hardlink_to(path)
        episodes.append(row)
    write_json(directory/"summary.json", {"plan_sha256": digest(plan), "episodes": episodes,
                                         "recordings": len(episodes), "successes": len(episodes), "errors": 0})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("replayed", type=Path)
    parser.add_argument("--validation-layout", type=int, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    stock, left = verified(args.control)
    variant, right = verified(args.replayed)
    if left.keys() != right.keys():
        raise ValueError("Palette ablation requires an exact replay of every eligible source demonstration")
    validation = set(args.validation_layout)
    if not validation or not validation <= {row["layout"] for _,row in left.values()}:
        raise ValueError("Offline selection must hold out declared demonstrated floor plans")
    withheld, baseline, mixed, swapped, evidence = [],[],[],[],[]
    index = 0
    for case in sorted(left):
        path_a,a = left[case]
        path_b,b = right[case]
        original, transformed = Episode(path_a), Episode(path_b)
        if (variant[case]["source_archive_sha256"] != a["sha256"] or a["layout"] != b["layout"]
                or not np.array_equal(original.data["action"],transformed.data["action"])
                or not np.array_equal(original.data["state"],transformed.data["state"])
                or not np.array_equal(original.data["reward"],transformed.data["reward"])):
            raise ValueError(f"Paired material source altered the actual demonstration for {case}")
        baseline.append((path_a,stock[case]))
        if a["layout"] in validation:
            mixed.append((path_a,stock[case]))
            withheld.append(a["sha256"])
            continue
        use_style = index % 2 == 0
        index += 1
        if use_style:
            swapped.append((path_b,variant[case]))
        else:
            mixed.append((path_a,stock[case]))
        evidence.append({"group": a["group"], "seed": a["seed"], "layout": a["layout"], "steps": a["steps"],
                         "control_archive_sha256": a["sha256"], "authored_archive_sha256": b["sha256"],
                         "changed_in_treatment": use_style})
    args.output.mkdir(parents=True,exist_ok=False)
    materialize(args.control,baseline,args.output/"control")
    materialize(args.control,mixed,args.output/"treatment-native")
    materialize(args.replayed,swapped,args.output/"treatment-authored")
    write_json(args.output/"ablation.json", {"fit_trajectories": len(evidence), "authored_trajectories": len(swapped),
                                             "offline_holdout": withheld, "validation_layouts": sorted(validation),
                                             "fit_action_count": sum(row["steps"] for row in evidence), "pairs": evidence})


if __name__ == "__main__":
    main()
