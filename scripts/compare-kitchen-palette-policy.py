"""Measure frozen visual-policy transfer to original palettes on matched physical starts."""

import argparse
import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_audit import checkpoint_identity
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks

MATCH_FIELDS = ("native_state_sha256", "public_proprio_sha256", "instruction", "horizon")


def trials():
    source = Path(__file__).with_name("compare-kitchen-policies.py")
    spec = importlib.util.spec_from_file_location("roboscenario_native_policy_trials", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--model-python", type=Path, required=True)
    parser.add_argument("--model-entry", type=Path, required=True)
    parser.add_argument("--room", action="append", required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    identity = checkpoint_identity(args.checkpoint)
    groups = [g for g in plan["groups"] if g["split"] == "evaluation" and g["room"] in args.room
              and g["config"]["task"] == STATION_CLOSE_TASK]
    if {g["room"] for g in groups} != set(args.room):
        raise ValueError("Require explicit original rooms held out by the appearance suite")
    if identity["seen_layouts"] & {g["config"]["kwargs"]["layout_and_style_ids"][0][0] for g in groups}:
        raise ValueError("The frozen policy's source layouts must be disjoint from evaluation")
    register_tasks()
    trial = trials()
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output/"protocol.json", {"plan_sha256": digest(plan), "rooms": args.room,
                                            "weights_sha256": identity["weights_sha256"], "match_fields": MATCH_FIELDS})
    command = [str(args.model_python), str(args.model_entry), "serve", "--replan", "3",
               "--checkpoint", str(args.checkpoint)]
    cases = []
    for group in groups:
        original = deepcopy(group["config"])
        spec = original["kwargs"]["room_blueprint"]
        appearance, checksum = spec.pop("appearance"), spec.pop("appearance_sha256")
        if checksum != digest(appearance):
            raise ValueError("Changed visual input contract")
        base, styled = TaskConfig.from_dict(original), TaskConfig.from_dict(group["config"])
        for seed in plan["suite"]["seeds"]:
            folder = args.output/f"{group['id']}-seed-{seed}"
            folder.mkdir()
            pair = {"group": group["id"], "seed": seed, "appearance_sha256": checksum}
            left = trial(base, seed, folder, "native_materials", command)
            right = (trial(styled, seed, folder, "authored_palette", command, expected=left["receipt"],
                           match_fields=MATCH_FIELDS) if left["status"] == "completed" else {"status": "control_error"})
            pair.update(native_materials=left, authored_palette=right)
            if left["status"] == right["status"] == "completed":
                if left["weights_sha256"] != right["weights_sha256"] or left["weights_sha256"] != identity["weights_sha256"]:
                    raise ValueError("The comparison did not run the same frozen policy weights")
                pixels_a, pixels_b = [Episode(folder/arm["archive"]).images(0) for arm in (left, right)]
                pair["changed_rgb_fraction"] = {cam: float(np.any(pixels_a[cam] != pixels_b[cam],axis=2).mean())
                                                for cam in pixels_a}
                if not max(pair["changed_rgb_fraction"].values()) > .05:
                    raise ValueError("No material RGB perturbation in the physically matched episode")
            cases.append(pair)
            write_json(folder/"pair.json", pair)
            print(group["room"], seed, left.get("success"), right.get("success"), flush=True)
    matched = [row for row in cases if "changed_rgb_fraction" in row]
    write_json(args.output/"summary.json", {"scope": "Frozen observation-only policy; matched physics, changed materials",
                                           "scheduled": len(cases), "matched": len(matched), "episodes": cases,
                                           **{arm: sum(row[arm]["success"] for row in matched)
                                              for arm in ("native_materials", "authored_palette")}})
    return int(len(matched) != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
