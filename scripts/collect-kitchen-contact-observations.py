"""Collect geometric labels along a frozen policy's actual training-room visits."""

import argparse
import json
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter
from robogogogo.workbench.policies import ProcessPolicy

from roboscenario.kitchen import PLAN, digest, file_hash, write_json
from roboscenario.kitchen_affordances import AffordanceLabels
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import STATION_MUG_TASK, register_tasks


def capture(config, seed, args, row):
    env = make_environment(config)
    try:
        obs = env.reset(seed)
        labels = AffordanceLabels(env)
        first = observation_hash(obs)
        points = [labels.frame(0)]
        path = args.output / f"{row['group']}-seed-{seed}"
        with path.with_suffix(".log").open("x") as log:
            policy = ProcessPolicy(args.student_command, env.spec, seed=seed, stderr=log)
            try:
                if (policy.metadata.get("uses_privileged_state") is not False
                        or policy.metadata.get("weights_sha256") != args.weights_sha256):
                    raise ValueError("Only the declared frozen public policy may create these observations")
                writer = EpisodeWriter(args.output, env.spec, obs, seed=seed, policy={
                    "name": "frozen-public-contact-explorer", "runtime": policy.metadata,
                })
                try:
                    for tick in range(1, args.ticks+1):
                        action = env.spec.validate_action(policy.act(obs, instruction=env.spec.config.instruction))
                        result = env.step(action)
                        writer.append(action, result)
                        obs = result.observation
                        ended = result.terminated or result.truncated
                        if tick % args.stride == 0 or ended or tick == args.ticks:
                            points.append(labels.frame(tick))
                        if ended:
                            break
                    archive = path.with_suffix(".zip")
                    writer.save(archive, end_reason="native_success" if result.success else "contact_observation_budget")
                finally:
                    writer.close()
            finally:
                policy.close()
        fingerprint = file_hash(archive)
        episode = Episode(archive)
        if (episode.steps != tick or observation_hash(episode.observation(0)) != first
                or episode.summary()["success"] is not result.success):
            raise ValueError("The contact observation recording disagrees with the native rollout")
        file = path.with_suffix(".json")
        write_json(file, {"scope": "Training contact targets only. Student actions are not imitation targets.",
                          "archive_sha256": fingerprint, "task": config.task, "target": labels.target,
                          "steps": tick, "stride": args.stride, "public_start_sha256": first, "frames": points})
        row.update(archive=str(archive.resolve()), sha256=fingerprint, labels=file.name,
                   labels_sha256=file_hash(file), steps=tick, frames=len(points), native_success=result.success)
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--weights-sha256", required=True)
    parser.add_argument("--layout", action="append", type=int, required=True)
    parser.add_argument("--ticks", type=int, default=180)
    parser.add_argument("--stride", type=int, default=4)
    parser.add_argument("--student-command", nargs=argparse.REMAINDER, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    groups = []
    for group in plan["groups"]:
        cfg = group["config"]
        [(layout, style)] = cfg["kwargs"]["layout_and_style_ids"]
        if group["split"] == "training" and cfg["task"] == STATION_MUG_TASK and layout in args.layout:
            groups.append((group["id"], layout, style, TaskConfig.from_dict(cfg)))
    if (plan["schema"] != PLAN or {layout for _, layout, _, _ in groups} != set(args.layout)
            or not groups or not 1 <= args.stride <= args.ticks < min(cfg.max_steps for _, _, _, cfg in groups)):
        raise ValueError("Choose explicit training-only layouts and a bounded pre-horizon observation budget")
    register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    plan_hash = digest(plan)
    write_json(args.output / "plan.json", plan)
    entries = []
    for group, layout, style, cfg in groups:
        for seed in plan["suite"]["seeds"]:
            row = {"group": group, "layout": layout, "style": style, "seed": seed, "plan_sha256": plan_hash,
                   "origin": "student_observations", "labels": None, "error": None}
            try:
                capture(cfg, seed, args, row)
            except (ValueError, RuntimeError) as error:
                row["error"] = f"{type(error).__name__}: {error}"
            entries.append(row)
            print(json.dumps(row), flush=True)
    write_json(args.output / "summary.json", {"task": STATION_MUG_TASK, "sources": [plan_hash], "episodes": entries,
                                             "student_weights_sha256": args.weights_sha256,
                                             "frames": sum(row.get("frames", 0) for row in entries),
                                             "errors": sum(row["error"] is not None for row in entries)})
    return int(any(row["error"] is not None for row in entries))


if __name__ == "__main__":
    raise SystemExit(main())
