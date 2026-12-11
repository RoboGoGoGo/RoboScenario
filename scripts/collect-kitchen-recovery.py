"""Record expert actions from states reached by an observation-only student."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter
from robogogogo.workbench.policies import ProcessPolicy

from roboscenario.cookware_transfer_teacher import CookwareTransferTeacher
from roboscenario.drawer_teacher import DrawerCloseRecoveryTeacher
from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, STATION_MUG_TASK, register_tasks


def recovery_expert(env):
    task = env.spec.config.task
    if task == STATION_CLOSE_TASK:
        return DrawerCloseRecoveryTeacher(env)
    if task == STATION_MUG_TASK:
        return CookwareTransferTeacher(
            env, recover_reach=True, carry_contact=True, carry_route=True, reorient=True,
        )
    raise ValueError(f"No recovery expert registered for {task}")


def collect(group, seed, prefix_steps, command, out, expected_weights):
    config = TaskConfig.from_dict(group["config"])
    env, student, writer = make_environment(config), None, None
    identity = f"{group['id']}-seed-{seed}"
    row = {"group": group["id"], "room": group["room"], "split": group["split"],
           "seed": seed, "error": None, "success": None, "archive": None, "steps": 0}
    try:
        initial = obs = env.reset(seed)
        actions = []
        ended = False
        with (out / f"{identity}-student.log").open("x") as log:
            student = ProcessPolicy(command, env.spec, seed=seed, stderr=log)
            if (student.metadata.get("weights_sha256") != expected_weights
                    or student.metadata.get("uses_privileged_state") is not False):
                raise ValueError("Student must be the declared observation-only checkpoint")
            for _ in range(prefix_steps):
                action = env.spec.validate_action(student.act(obs, instruction=env.spec.config.instruction))
                result = env.step(action)
                obs = result.observation
                actions.append(action.tolist())
                if result.terminated or result.truncated:
                    ended = True
                    break
            student.close()
            student = None
        receipt = out / f"{identity}-student-prefix.json"
        write_json(receipt, {
            "weights_sha256": expected_weights, "reset_sha256": observation_hash(initial),
            "intervention_sha256": observation_hash(obs), "actions": actions,
            "student_terminated_before_intervention": ended,
        })
        row.update({"student_prefix": receipt.name, "student_prefix_sha256": file_hash(receipt)})
        if ended:
            row["error"] = "No intervention needed before the student episode ended"
            return row
        expert = recovery_expert(env)
        writer = EpisodeWriter(out, env.spec, replace(obs, timestamp=0.0), seed=seed, policy={
            "name": "roboscenario-recovery-expert-v1",
            "runtime": {"uses_privileged_state": True, "prefix_steps": len(actions),
                        "student_prefix_sha256": row["student_prefix_sha256"]},
        })
        for step in range(config.max_steps - len(actions)):
            action = env.spec.validate_action(expert.action())
            result = env.step(action)
            writer.append(action, replace(
                result, observation=replace(result.observation, timestamp=(step + 1) / config.control_hz)
            ))
            if result.terminated or result.truncated:
                break
        archive = out / f"{identity}.zip"
        writer.save(archive, end_reason="native_success" if result.success else "horizon")
        verified = Episode(archive)
        if verified.summary()["success"] is not result.success:
            raise ValueError("Expert suffix disagrees with native episode outcome")
        row.update({"success": result.success, "steps": verified.steps,
                    "archive": archive.name, "archive_sha256": file_hash(archive)})
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    finally:
        if student is not None:
            student.close()
        if writer is not None:
            writer.close()
        env.close()
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--weights-sha256", required=True)
    parser.add_argument("--room", action="append", required=True)
    parser.add_argument("--task", choices=(STATION_CLOSE_TASK, STATION_MUG_TASK),
                        default=STATION_CLOSE_TASK)
    parser.add_argument("--prefix", type=int, default=85)
    parser.add_argument("--student-command", nargs=argparse.REMAINDER, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    groups = [g for g in plan["groups"] if g["split"] == "training"
              and g["config"]["task"] == args.task and g["room"] in args.room]
    if (not groups or {g["room"] for g in groups} != set(args.room)
            or not 1 <= args.prefix < min(g["config"]["max_steps"] for g in groups)):
        raise ValueError("Interventions require explicit training-only rooms and a pre-horizon student prefix")
    register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "plan.json", plan)
    write_json(args.output / "protocol.json", {
        "plan_sha256": digest(plan), "task": args.task, "prefix_steps": args.prefix,
        "rooms": sorted(args.room),
        "student_weights_sha256": args.weights_sha256, "collector_sha256": file_hash(__file__),
    })
    rows = []
    for group in groups:
        for seed in plan["suite"]["seeds"]:
            row = collect(group, seed, args.prefix, args.student_command, args.output, args.weights_sha256)
            rows.append(row)
            print(json.dumps(row), flush=True)
    write_json(args.output / "summary.json", {
        "scope": "Recovery expert suffixes from frozen student states; never imitate the student prefix",
        "plan_sha256": digest(plan), "episodes": rows,
        "successes": sum(row["success"] is True and row["error"] is None for row in rows),
        "recordings": sum(row["archive"] is not None for row in rows),
        "errors": sum(row["error"] is not None for row in rows),
    })
    return 0 if not any(row["error"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
