"""Diagnose perception error after observation-only microwave trials finish."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import write_json
from roboscenario.kitchen_affordances import AffordanceLabels


def reset_target(episode):
    for _ in range(8):
        env = make_environment(episode.spec.config)
        try:
            public = env.reset(episode.manifest["seed"])
            if not np.array_equal(public.state, episode.data["state"][0]) or any(
                not np.array_equal(public.images[key], expected) for key, expected in episode.images(0).items()
            ):
                continue
            return AffordanceLabels(env).frame(0)
        finally:
            env.close()
    raise RuntimeError("No exact match to the archived public reset")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads((args.run / "summary.json").read_text())
    items = []
    for row in summary["episodes"]:
        if not row["archive_receipt"]:
            continue
        path = args.run / row["archive_receipt"]["archive"]
        episode = Episode(path)
        true = reset_target(episode)
        values = []
        for stream in sorted(path.parent.glob("*-policy.log")):
            for line in stream.read_text().splitlines():
                if not line.startswith("{"):
                    continue
                value = json.loads(line)
                if "estimated_target_xyz_m" in value:
                    error = np.array(value["estimated_target_xyz_m"]) - true["target_xyz_base_m"]
                    values.append({"tick": value["tick"], "stage": value["stage"],
                                   "error_vector_m": error.tolist(), "error_m": float(np.linalg.norm(error))})
        current = {"group": row["group"], "success": row["success"], "ticks": values,
                   "true_start": true, "min_error_m": min((v["error_m"] for v in values), default=None)}
        items.append(current)
        print(row["group"], current["min_error_m"], flush=True)
    write_json(args.output, {"scope": "Post-run perception diagnosis against the matched reset; not inference input",
                             "episodes": items})


if __name__ == "__main__":
    main()
