"""Check the authored object-on-worktop predicate independently of its teacher."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robocasa.utils.object_utils import check_obj_fixture_contact
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import (
    STATION_MUG_TASK,
    STATION_PANTRY_CLOSE_TASK,
    STATION_PANTRY_TASK,
    STATION_TRANSFER_CLOSE_TASK,
    STATION_TRAY_TASK,
    register_tasks,
)


def check(config, seed):
    adapter = make_environment(replace(TaskConfig.from_dict(config), cameras=()))
    try:
        adapter.reset(seed)
        env = adapter.env
        obj = env.objects["obj"]
        source = check_obj_fixture_contact(env, "obj", env.source_counter)
        initially_successful = bool(env._check_success())
        p0, px, py, pz = env.prep_counter.get_ext_sites(relative=False)
        target = (px + py) / 2
        target[2] = pz[2] + 0.036
        joint = obj.joints[0]

        def place(z):
            env.sim.data.set_joint_qpos(joint, [*target[:2], z, 1, 0, 0, 0])
            env.sim.data.set_joint_qvel(joint, np.zeros(6))
            env.sim.forward()

        place(target[2] + 0.34)
        floating_failed = not env._check_success()
        ordered = config["task"] in (STATION_TRANSFER_CLOSE_TASK,STATION_PANTRY_CLOSE_TASK)
        if ordered:
            env.drawer.close_door(env)
            env.sim.forward()
        place(target[2])
        native_result = False
        for _ in range(16):
            step = adapter.step(np.zeros(len(adapter.spec.action_names)))
            native_result |= step.success is True
            if step.terminated or step.truncated:
                break
        actual_contact = check_obj_fixture_contact(env, "obj", env.prep_counter)
        checks = {"initially_supported_by_source": bool(source), "initially_failed": not initially_successful,
                  "floating_over_target_failed": bool(floating_failed),
                  "target_support_detected": bool(actual_contact)}
        if ordered:
            checks["premature_close_rejected"] = not native_result
            env.drawer.open_door(env)
            env.sim.forward()
            checks["open_drawer_remains_incomplete"] = not env._check_success()
            checks["transfer_phase_recorded"] = env.transfer_phase_completed
            env.drawer.close_door(env)
            env.sim.forward()
            checks["correct_order_passed"] = bool(env._check_success())
            place(target[2] + 0.34)
            checks["final_placement_remains_required"] = not env._check_success()
        else:
            checks["correct_placement_passed"] = native_result
        physical = {}
        if config["task"] in (STATION_PANTRY_TASK,STATION_PANTRY_CLOSE_TASK):
            mass = float(env.sim.model.body_mass[env.sim.model.body_name2id(obj.root_body)])
            physical = {"pantry_preset":env.package.name,"package_shape":env.package.shape,
                        "native_mass_kg":mass,"intended_mass_kg":env.package.mass}
            checks["intended_mass_preserved"] = abs(mass-env.package.mass)<1e-8
        return {"checks": checks, "passed": all(checks.values()), "source": env.source_counter.name,
                "destination": env.prep_counter.name, **physical}
    finally:
        adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--task", choices=(STATION_MUG_TASK,STATION_TRAY_TASK,STATION_TRANSFER_CLOSE_TASK,
                                      STATION_PANTRY_TASK,STATION_PANTRY_CLOSE_TASK),
                   default=STATION_MUG_TASK)
    args = p.parse_args()
    register_tasks()
    plan = json.loads(args.plan.read_text())
    rows = []
    for group in plan["groups"]:
        if group["config"]["task"] != args.task:
            continue
        for seed in plan["suite"]["seeds"]:
            row = {"group": group["id"], "seed": seed, **check(group["config"], seed)}
            print(json.dumps(row), flush=True)
            rows.append(row)
    if not rows:
        raise ValueError("Choose a plan for the authored cookware task")
    write_json(args.output, {"scope": "Controlled object states, not native robot wins", "results": rows})
    return int(not all(row["passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
