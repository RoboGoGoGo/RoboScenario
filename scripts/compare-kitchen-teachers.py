"""Compare contact teachers with exact matched native starts and record both arms."""

import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter

from roboscenario import drawer_teacher, kitchen_teachers, press_recovery
from roboscenario.kitchen import digest, file_hash, write_json


def receipt(env, observation):
    seen = hashlib.sha256(observation.state.tobytes())
    for name, image in sorted(observation.images.items()):
        seen.update(name.encode())
        seen.update(image.tobytes())
    model = env.env.sim
    physical = hashlib.sha256(model.data.qpos.tobytes())
    physical.update(model.data.qvel.tobytes())
    return {
        "public": seen.hexdigest(),
        "qpos_qvel": physical.hexdigest(),
        "instruction": env.spec.config.instruction,
        "horizon": env.spec.config.max_steps,
    }


def episode(config, seed, folder, teacher, factory, *, required=None, attempts=8):
    rejected = []
    for _ in range(attempts):
        env = make_environment(config)
        try:
            initial = env.reset(seed)
            fingerprint = receipt(env, initial)
            if required and required != fingerprint:
                rejected.append(fingerprint)
                continue
            model = factory(env)
            writer = EpisodeWriter(
                folder,
                env.spec,
                initial,
                seed=seed,
                policy={
                    "name": teacher,
                    "runtime": {
                        "uses_instruction": False,
                        "uses_privileged_state": True,
                    },
                },
            )
            try:
                for step in range(config.max_steps):
                    action = model.action()
                    outcome = env.step(action)
                    writer.append(action, outcome)
                    if outcome.terminated or outcome.truncated:
                        break
                archive = folder / f"{teacher}.zip"
                writer.save(archive, end_reason="native_success" if outcome.success else "horizon")
                verified = Episode(archive)
                if verified.summary()["success"] is not outcome.success:
                    raise ValueError("Native result differs from recorded result")
                return {
                    "status": "completed",
                    "success": outcome.success,
                    "steps": step + 1,
                    "receipt": fingerprint,
                    "earlier_rejected_starts": rejected,
                    "archive": archive.name,
                    "archive_sha256": file_hash(archive),
                    **getattr(model, "counts", {}),
                }
            finally:
                writer.close()
        finally:
            env.close()
    return {"status": "reset_mismatch", "earlier_rejected_starts": rejected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--split", choices=("all", "training", "evaluation"), default="all")
    parser.add_argument("--room", action="append", help="Restrict this worker to named rooms")
    parser.add_argument("--family", choices=("microwave", "microwave-base", "drawer"), default="microwave")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    if args.family in ("microwave", "microwave-base"):
        task = "TurnOnMicrowave"
        source = (kitchen_teachers, press_recovery)
        control_runner = ("stationary-v1", kitchen_teachers.MicrowavePressTeacher)
        candidate_runner = ("stationary-recovery-v1", stationary_microwave)
        if args.family == "microwave-base":
            control_runner = candidate_runner
            candidate_runner = ("mobile-recovery-v1", partial(press_recovery.RecoveringMicrowaveTeacher, mobile=True))
    else:
        task = "CloseDrawer"
        source = (drawer_teacher,)
        control_runner = ("drawer-close-v1", drawer_teacher.DrawerCloseTeacher)
        candidate_runner = ("drawer-close-recovery-v1", drawer_teacher.DrawerCloseRecoveryTeacher)
    cases = [
        g
        for g in plan["groups"]
        if g["config"]["task"] == task
        and g["config"]["robots"] == ["PandaOmron"]
        and (args.split == "all" or args.split == g["split"])
        and (not args.room or g["room"] in args.room)
    ]
    if not cases:
        raise ValueError(f"Need native {task} groups")
    if args.room and set(args.room) != {g["room"] for g in cases}:
        raise ValueError(f"Each selected room must contain the native {task} task")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    write_json(
        output / "protocol.json",
        {
            "plan_sha256": digest(plan),
            "split": args.split,
            "gated_starts": "identical public RGB/proprio and qpos/qvel",
            "task": task,
            "seeds": plan["suite"]["seeds"],
            "cases": [g["id"] for g in cases],
            "source_sha256": {
                Path(m.__file__).name: file_hash(m.__file__)
                for m in source
            },
        },
    )
    rows = []
    for group in cases:
        config = TaskConfig.from_dict(group["config"])
        for seed in plan["suite"]["seeds"]:
            folder = output / f"{group['id']}-seed-{seed}"
            folder.mkdir()
            control = episode(config, seed, folder, *control_runner)
            candidate = episode(
                config, seed, folder, *candidate_runner, required=control["receipt"]
            )
            row = {
                "id": group["id"],
                "split": group["split"],
                "seed": seed,
                "control": control,
                "candidate": candidate,
            }
            rows.append(row)
            write_json(folder / "comparison.json", row)
            print(
                group["id"],
                seed,
                control.get("success"),
                candidate.get("success"),
                candidate["status"],
                flush=True,
            )
    paired = [row for row in rows if row["candidate"]["status"] == "completed"]
    counts = []
    for split in ("training", "evaluation"):
        matches = [row for row in paired if row["split"] == split]
        counts.append(
            {
                "split": split,
                "pairs": len(matches),
                "control": sum(r["control"]["success"] for r in matches),
                "candidate": sum(r["candidate"]["success"] for r in matches),
            }
        )
    write_json(
        output / "summary.json",
        {
            "scope": "Native teacher comparison, not learned policy",
            "matched": len(paired),
            "scheduled": len(rows),
            "by_split": counts,
            "episodes": rows,
        },
    )
    return 0 if len(paired) == len(rows) else 1


def stationary_microwave(adapter):
    return press_recovery.RecoveringMicrowaveTeacher(adapter, mobile=False)


if __name__ == "__main__":
    raise SystemExit(main())
