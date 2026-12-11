"""Compare a frozen action model with a candidate from identical native resets."""

import argparse
import importlib.util
import json
from pathlib import Path

from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_audit import checkpoint_identity
from roboscenario.kitchen_tasks import (
    STATION_CLOSE_TASK,
    STATION_MUG_TASK,
    STATION_PANTRY_TASK,
    register_tasks,
)


def trial_module():
    path = Path(__file__).with_name("compare-kitchen-policies.py")
    spec = importlib.util.spec_from_file_location("kitchen_policy_trials", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    treatment = parser.add_mutually_exclusive_group(required=True)
    treatment.add_argument("--detector", type=Path)
    treatment.add_argument("--mug-detector", type=Path)
    treatment.add_argument("--pantry-detector",type=Path)
    treatment.add_argument("--candidate-checkpoint", type=Path)
    parser.add_argument("--proprio-calibration", type=Path)
    parser.add_argument("--mug-guided-grasp", action="store_true")
    parser.add_argument("--pantry-keypoints-only",action="store_true")
    parser.add_argument("--zero-missing-views", action="store_true")
    parser.add_argument("--model-entry", required=True, type=Path)
    parser.add_argument("--model-python", required=True, type=Path)
    parser.add_argument("--task", choices=(STATION_CLOSE_TASK, STATION_MUG_TASK, STATION_PANTRY_TASK),
                        default=STATION_CLOSE_TASK)
    parser.add_argument("--room", action="append", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.detector and args.task != STATION_CLOSE_TASK:
        parser.error("The visual recovery detector is only qualified on the station drawer")
    if args.mug_detector and (args.task != STATION_MUG_TASK or not args.proprio_calibration):
        parser.error("Mug visual acquisition needs the mug task and public tool-frame calibration")
    if args.mug_guided_grasp and not args.mug_detector:
        parser.error("Mug guided grasp requires the locked mug detector")
    if args.pantry_detector and (args.task!=STATION_PANTRY_TASK or not args.proprio_calibration):
        parser.error("Pantry visual acquisition requires a package task and public tool-frame calibration")
    if args.pantry_keypoints_only and not args.pantry_detector:
        parser.error("Pantry keypoint-only acquisition requires a verified package detector")
    plan = json.loads(args.plan.read_text())
    groups = [row for row in plan["groups"] if row["split"] == "evaluation"
              and row["config"]["task"] == args.task and row["room"] in args.room]
    if {row["room"] for row in groups} != set(args.room):
        raise ValueError("Comparison requires declared evaluation-only station rooms")
    policy = json.loads((args.checkpoint / "checkpoint.json").read_text())
    source = checkpoint_identity(args.checkpoint)
    seen = source["seen_layouts"]
    checkpoint_sha = source["weights_sha256"]
    if checkpoint_sha != policy["weights_sha256"]:
        raise ValueError("Frozen action-policy weights changed")
    if args.detector:
        detector = json.loads((args.detector / "detector.json").read_text())
        detector_sha = file_hash(args.detector / "model.safetensors")
        if detector_sha != detector["weights_sha256"] or detector["target_task"] != STATION_CLOSE_TASK:
            raise ValueError("Frozen detector changed or task mismatched")
        seen.update(detector["training_layouts"])
        seen.update(detector["validation_layouts"])
        variant = "visual_recovery"
        variant_args = ["--checkpoint", str(args.checkpoint), "--drawer-detector", str(args.detector)]
        record = {"detector_sha256": detector_sha,
                  "recovery_sha256": file_hash(args.model_entry.with_name("kitchen_drawer_recovery.py"))}
    elif args.mug_detector:
        detector = json.loads((args.mug_detector / "detector.json").read_text())
        detector_sha = file_hash(args.mug_detector / "model.safetensors")
        if detector_sha != detector["weights_sha256"] or detector["target_task"] != STATION_MUG_TASK:
            raise ValueError("Frozen mug detector changed or task mismatched")
        seen.update(detector["training_layouts"])
        seen.update(detector["validation_layouts"])
        variant = "visual_acquisition"
        variant_args = ["--checkpoint", str(args.checkpoint), "--mug-detector", str(args.mug_detector),
                        "--proprio-calibration", str(args.proprio_calibration)]
        if args.mug_guided_grasp:
            variant_args.append("--mug-guided-grasp")
        record = {"detector_sha256": detector_sha, "tool_calibration_sha256": file_hash(args.proprio_calibration),
                  "guided_grasp": args.mug_guided_grasp,
                  "mug_acquisition_sha256": file_hash(args.model_entry.with_name("kitchen_mug_acquire.py"))}
    elif args.pantry_detector:
        detector = json.loads((args.pantry_detector/"detector.json").read_text())
        detector_sha = file_hash(args.pantry_detector/"model.safetensors")
        if detector_sha!=detector["weights_sha256"] or detector["target_task"]!=STATION_PANTRY_TASK:
            raise ValueError("Frozen pantry detector changed or task mismatched")
        seen.update(detector["training_layouts"])
        seen.update(detector["validation_layouts"])
        profile = json.loads(args.proprio_calibration.read_text())
        if profile["contract"]!=policy["contract"]:
            raise ValueError("Public pantry tool calibration differs from the fitted policy contract")
        variant = "pantry_acquisition"
        variant_args = ["--checkpoint",str(args.checkpoint),"--pantry-detector",str(args.pantry_detector),
                        "--proprio-calibration",str(args.proprio_calibration)]
        if args.pantry_keypoints_only:
            variant_args.append("--pantry-keypoints-only")
        record = {"detector_sha256":detector_sha,"tool_calibration_sha256":file_hash(args.proprio_calibration),
                  "pantry_keypoints_only":args.pantry_keypoints_only,
                  "pantry_acquisition_sha256":file_hash(args.model_entry.with_name("kitchen_pantry_acquire.py"))}
    else:
        retrained = json.loads((args.candidate_checkpoint / "checkpoint.json").read_text())
        variant = "retrained"
        variant_args = ["--checkpoint", str(args.candidate_checkpoint)]
        candidate_sha = file_hash(args.candidate_checkpoint / "model.safetensors")
        if (candidate_sha != retrained["weights_sha256"] or policy["contract"] != retrained["contract"]
                or policy["schema"] != retrained["schema"]):
            raise ValueError("Candidate does not use the locked model and public-control contract")
        seen.update(checkpoint_identity(args.candidate_checkpoint)["seen_layouts"])
        record = {"candidate_weights_sha256": candidate_sha}
    if seen & {row["config"]["kwargs"]["layout_and_style_ids"][0][0] for row in groups}:
        raise ValueError("The action policy or visual detector saw an evaluation floor plan during fitting")
    watched = [args.model_entry,args.checkpoint/"model.safetensors"]
    if args.pantry_detector:
        watched.extend(args.model_entry.with_name(name) for name in (
            "kitchen_pantry_acquire.py","kitchen_mug_acquire.py","kitchen_stereo_servo.py","kitchen_vision_detector.py",
        ))
        watched.extend((args.pantry_detector/"model.safetensors",args.proprio_calibration))
    source_hashes = {str(path):file_hash(path) for path in watched}

    def check_sources():
        if any(file_hash(Path(path))!=checksum for path,checksum in source_hashes.items()):
            raise ValueError("A pinned policy source or artifact changed during this comparison")

    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "protocol.json", {
        "plan_sha256": digest(plan), "checkpoint_sha256": checkpoint_sha,
        "entry_sha256": file_hash(args.model_entry), **record,
        "task": args.task,
        "pinned_sources_sha256": source_hashes,
        "rooms": sorted(args.room), "seeds": plan["suite"]["seeds"],
    })
    core = trial_module()
    register_tasks()
    command = [str(args.model_python), str(args.model_entry), "serve", "--replan", "3"]
    if args.zero_missing_views:
        command.append("--zero-missing-views")
    rows = []
    for group in groups:
        config = TaskConfig.from_dict(group["config"])
        for seed in plan["suite"]["seeds"]:
            check_sources()
            destination = args.output / f"{group['id']}-seed-{seed}"
            destination.mkdir()
            control = core.trial(config, seed, destination, "action",
                                 command + ["--checkpoint", str(args.checkpoint)])
            recovery = (
                core.trial(config, seed, destination, variant.replace("_", "-"),
                           command + variant_args, expected=control["receipt"])
                if control["status"] == "completed" else {"status": "control_error"}
            )
            check_sources()
            row = {"room": group["room"], "seed": seed, "sensor_profile": group.get("sensor_profile", "three-rgb"),
                   "action": control, variant: recovery}
            rows.append(row)
            write_json(destination / "pair.json", row)
            print(group["room"], seed, control.get("success"), recovery.get("success"), flush=True)
    matched = [row for row in rows if row[variant]["status"] == "completed"]
    write_json(args.output / "summary.json", {
        "scope": "Exact paired native observation-only comparison, not an official benchmark",
        "scheduled": len(rows), "matched": len(matched), "episodes": rows,
        "action_successes": sum(row["action"]["success"] is True for row in matched),
        f"{variant}_successes": sum(row[variant]["success"] is True for row in matched),
        "candidate_only": sum(row[variant]["success"] and not row["action"]["success"] for row in matched),
        "control_only": sum(row["action"]["success"] and not row[variant]["success"] for row in matched),
    })
    return 0 if len(matched) == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
