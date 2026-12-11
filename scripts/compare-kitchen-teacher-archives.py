"""Audit and compare two complete scripted campaigns on the same public resets."""

import argparse
import importlib.util
from pathlib import Path

from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import write_json
from roboscenario.kitchen_audit import observation_hash


def audit_tool():
    spec = importlib.util.spec_from_file_location(
        "native_campaign_audit", Path(__file__).with_name("audit-kitchen-station-campaigns.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare(control, candidate, task):
    audit = audit_tool()
    left, right = (
        {row["case"]: row for row in audit.audit_campaign(root, task)["rows"]} for root in (control, candidate)
    )
    if left.keys() != right.keys():
        raise ValueError("Scripted campaigns must contain identical declared task cases")
    pairs = []
    for case in sorted(left):
        baseline, treatment = left[case], right[case]
        pair = {"case": case, "split": baseline["split"], "control": baseline["success"],
                "candidate": treatment["success"], "matched_public_start": False}
        if baseline["archive"] and treatment["archive"] and baseline["error"] is None and treatment["error"] is None:
            a, b = Episode(control / baseline["archive"]), Episode(candidate / treatment["archive"])
            pair["matched_public_start"] = (a.spec.config.to_dict() == b.spec.config.to_dict()
                                           and observation_hash(a.observation(0)) == observation_hash(b.observation(0)))
        pairs.append(pair)
    eligible = [row for row in pairs if row["matched_public_start"]]
    return {"scope": "Privileged teacher comparison, exact public starts only; no native qpos/qvel receipt",
            "task": task, "scheduled": len(pairs), "matched": len(eligible),
            "control": sum(row["control"] is True for row in eligible),
            "candidate": sum(row["candidate"] is True for row in eligible),
            "candidate_only": sum(row["candidate"] is True and row["control"] is not True for row in eligible),
            "control_only": sum(row["control"] is True and row["candidate"] is not True for row in eligible),
            "pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare(args.control, args.candidate, args.task)
    write_json(args.output, result)
    print(f"{result['matched']} exact public starts; {result['control']} vs {result['candidate']} wins")
    return int(result["matched"] != result["scheduled"])


if __name__ == "__main__":
    raise SystemExit(main())
