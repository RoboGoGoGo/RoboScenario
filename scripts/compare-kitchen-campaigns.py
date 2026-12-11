"""Compare recorded outcomes only where native configuration and public resets agree."""

import argparse
import json
from pathlib import Path

from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import write_json
from roboscenario.kitchen_audit import audit, observation_hash


def campaign(roots, checkpoint):
    cases = {}
    for root in roots:
        audit(root, split="evaluation", checkpoint=checkpoint)
        report = json.loads((root / "summary.json").read_text())
        for row in report["episodes"]:
            condition = row["group"], row["seed"]
            if condition in cases:
                raise ValueError(f"Campaign repeated condition {condition}")
            receipt = row["archive_receipt"]
            case = {"error": row["error"], "success": row["success"], "steps": row["steps"]}
            if receipt:
                path = root / receipt["archive"]
                ev = Episode(path)
                case.update({"archive": str(path), "sha256": receipt["sha256"],
                             "config": ev.spec.config.to_dict(), "public_start": observation_hash(ev.observation(0))})
            cases[condition] = case
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", action="append", type=Path, required=True)
    parser.add_argument("--candidate", action="append", type=Path, required=True)
    parser.add_argument("--control-checkpoint", type=Path, required=True)
    parser.add_argument("--candidate-checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = campaign(args.control, args.control_checkpoint)
    candidate = campaign(args.candidate, args.candidate_checkpoint)
    if base.keys() != candidate.keys():
        raise ValueError("Campaigns do not contain exactly the same declared case identities")
    rows = []
    for group, seed in sorted(base):
        left, right = base[group, seed], candidate[group, seed]
        paired = (left["error"] is None and right["error"] is None and left.get("public_start") is not None
                  and left.get("config") == right.get("config") and left["public_start"] == right.get("public_start"))
        rows.append({
            "group": group, "seed": seed, "matched_public_start": paired,
            "control": {k: v for k, v in left.items() if k != "config"},
            "candidate": {k: v for k, v in right.items() if k != "config"},
        })
    scored = [r for r in rows if r["matched_public_start"]]
    swaps = {
        "candidate_wins": sum(r["candidate"]["success"] is True and r["control"]["success"] is not True for r in scored),
        "control_wins": sum(r["control"]["success"] is True and r["candidate"]["success"] is not True for r in scored),
    }
    write_json(args.output, {
        "scope": "Matching native config, RGB and proprio at reset; historical qpos/qvel not compared",
        "scheduled": len(rows), "matched": len(scored),
        "control_successes": sum(r["control"]["success"] is True for r in scored),
        "candidate_successes": sum(r["candidate"]["success"] is True for r in scored),
        **swaps, "episodes": rows,
    })
    return int(len(scored) != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
