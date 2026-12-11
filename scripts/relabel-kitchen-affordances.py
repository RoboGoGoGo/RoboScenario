"""Backfill contact-target labels on archived native training observations."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_affordances import AffordanceLabels
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_data import collect_training
from roboscenario.kitchen_tasks import register_tasks


def relabel(path, archive_sha256, *, stride, prefix_path=None, prefix_sha256=None):
    record = Episode(path)
    runtime = record.manifest["policy"]["runtime"]
    target_reset = observation_hash(record.observation(0))
    native = make_environment(record.spec.config)
    try:
        prefix = None
        if prefix_sha256 is not None:
            if file_hash(prefix_path) != prefix_sha256 or runtime.get("student_prefix_sha256") != prefix_sha256:
                raise ValueError("The correction archive no longer matches its student prefix")
            prefix = json.loads(prefix_path.read_text())
            if (len(prefix["actions"]) != runtime["prefix_steps"]
                    or prefix["intervention_sha256"] != target_reset):
                raise ValueError("The student prefix did not lead to the archived correction")
        elif runtime.get("student_prefix_sha256"):
            raise ValueError("Recovery cases need a verified student prefix")
        found = False
        for _ in range(6):
            obs = native.reset(record.manifest["seed"])
            if prefix is not None:
                if observation_hash(obs) != prefix["reset_sha256"]:
                    continue
                for action in prefix["actions"]:
                    replay = native.step(action)
                    if replay.terminated or replay.truncated:
                        raise ValueError("The archived student prefix terminates early")
                    obs = replay.observation
            if observation_hash(obs) == target_reset:
                found = True
                break
        if not found:
            raise ValueError("Could not reproduce the exact public reset or intervention")
        labeler = AffordanceLabels(native)
        rows = [labeler.frame(0)]
        for camera in record.spec.config.cameras:
            stream = native.env._observables[f"{camera}_image"]
            stream.set_enabled(False)
            stream.set_active(False)
        max_state_error = 0.
        for tick, action in enumerate(record.data["action"], 1):
            raw, reward, done, _ = native.env.step(native.spec.validate_action(action))
            proprio = np.concatenate([np.asarray(raw[key]).ravel() for key in native.state_keys]).astype(np.float32)
            state = record.data["state"][tick]
            error = float(np.max(np.abs(proprio - state)))
            max_state_error = max(max_state_error, error)
            succeeded = bool(native.env._check_success())
            if (error > 2e-5 or not np.isfinite(error) or not np.isclose(reward, record.data["reward"][tick-1])
                    or ((succeeded or done) and tick != record.steps)):
                raise ValueError(f"Replay diverged at step {tick}, max proprio error {max_state_error:.3g}")
            if tick % stride == 0 or tick == record.steps:
                rows.append(labeler.frame(tick))
        if succeeded != record.summary()["success"]:
            raise ValueError("Native replay changed the terminal outcome")
        return {"scope": "Training-only replay labels. In-frame projection does not prove visibility.",
                "archive_sha256": archive_sha256, "task": record.spec.config.task, "target": labeler.target,
                "steps": record.steps, "stride": stride, "max_proprio_error": max_state_error,
                "public_start_sha256": target_reset, "frames": rows}
    finally:
        native.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--stride", type=int, default=4)
    parser.add_argument("--exclude-layout", type=int, action="append", default=[])
    args = parser.parse_args()
    if not 1 <= args.stride <= 40:
        raise ValueError("Use a replay stride between 1 and 40")
    archives, selection = collect_training(args.runs, combine_locked_suites=True)
    rows = {}
    for campaign in args.runs:
        for row in json.loads((campaign / "summary.json").read_text())["episodes"]:
            if row["archive"] is not None:
                rows[(campaign / row["archive"]).resolve()] = row
    work = [(archive, row) for archive, row in zip(archives, selection["kept"], strict=True)
            if row["layout"] not in args.exclude_layout and Episode(archive).spec.config.task == args.task]
    if not work:
        raise ValueError("No successful, verified training-only source episodes match this task")
    register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = []
    for archive, selected in work:
        row = rows[archive]
        prefix = row.get("student_prefix")
        result = {**selected, "archive": str(archive), "error": None, "labels": None}
        try:
            labels = relabel(archive, selected["sha256"], stride=args.stride,
                             prefix_path=archive.parent / prefix if prefix else None,
                             prefix_sha256=row.get("student_prefix_sha256"))
            path = args.output / f"{archive.stem}-affordances.json"
            write_json(path, labels)
            result.update(labels=path.name, labels_sha256=file_hash(path), frames=len(labels["frames"]),
                          max_proprio_error=labels["max_proprio_error"])
        except (RuntimeError, ValueError) as error:
            result["error"] = f"{type(error).__name__}: {error}"
        manifest.append(result)
        print(json.dumps(result), flush=True)
    write_json(args.output / "summary.json", {
        "task": args.task, "sources": selection["plan_sha256s"], "excluded_layouts": args.exclude_layout,
        "stride": args.stride, "episodes": manifest, "frames": sum(row.get("frames", 0) for row in manifest),
        "recordings": sum(row["labels"] is not None for row in manifest),
        "errors": sum(row["error"] is not None for row in manifest),
    })
    return int(any(row["error"] is not None for row in manifest))


if __name__ == "__main__":
    raise SystemExit(main())
