"""Diagnose physical drawer contacts, reach and articulation in development."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.drawer_open_teacher import DrawerOpenTeacher
from roboscenario.drawer_teacher import DrawerCloseRecoveryTeacher, DrawerCloseTeacher
from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import register_tasks


def probe(config, seed, *, recovery=False, opening=False):
    env = make_environment(replace(TaskConfig.from_dict(config), cameras=()))
    try:
        env.reset(seed)
        teacher_type = DrawerOpenTeacher if opening else DrawerCloseRecoveryTeacher if recovery else DrawerCloseTeacher
        teacher = teacher_type(env)
        controller = teacher.arm if opening else teacher.controller
        target_id = teacher.handle_id if opening else teacher.target_id
        lateral = teacher.side if opening else teacher.lateral
        sim = env.env.sim
        samples = []
        for tick in range(config["max_steps"]):
            if tick % 10 == 0:
                target = sim.data.geom_xpos[target_id].copy()
                error = controller.ref_pos - target
                contacts = set()
                for contact in sim.data.contact[:sim.data.ncon]:
                    names = [sim.model.geom_id2name(geom) or "" for geom in (
                        contact.geom1, contact.geom2
                    )]
                    if any("gripper0_right" in name for name in names):
                        contacts.add(" / ".join(names))
                samples.append({
                    "tick": tick, "stage": teacher.stage,
                    "attempt": teacher.retry if opening else teacher.attempt,
                    "recovery_state": getattr(teacher, "state", None),
                    "retries": getattr(teacher, "retry", None),
                    "open_fraction": next(iter(teacher.drawer.get_door_state(env.env).values())),
                    "tip_vs_handle_m": [float(error @ teacher.front),
                                        float(error @ lateral), float(error[2])],
                    "goal_error_m": float(np.linalg.norm(error - 0.17 * teacher.front)),
                    "contacts": sorted(contacts),
                })
            result = env.step(teacher.action())
            if result.terminated or result.truncated:
                break
        return {"success": result.success, "steps": tick + 1, "drawer": teacher.drawer.name,
                "samples": samples}
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--room", action="append", required=True)
    parser.add_argument("--recovery", action="store_true")
    parser.add_argument("--opening", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    register_tasks()
    selected = [row for row in plan["groups"] if row["room"] in args.room]
    rows = []
    for group in selected:
        for seed in plan["suite"]["seeds"]:
            row = {"group": group["id"], "seed": seed,
                   **probe(group["config"], seed, recovery=args.recovery, opening=args.opening)}
            rows.append(row)
            print(row["group"], row["success"], row["steps"], flush=True)
    write_json(args.output, {"scope": "Teacher development diagnostics", "results": rows})


if __name__ == "__main__":
    main()
