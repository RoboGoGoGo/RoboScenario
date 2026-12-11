"""Inspect where a stationary-base kitchen teacher stops making progress."""

import argparse
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from scipy.spatial.transform import Rotation

from roboscenario.dexterous_press import (
    DexterousMicrowaveTeacher,
    NavigatingDexterousMicrowaveTeacher,
)
from roboscenario.kitchen import write_json
from roboscenario.kitchen_teachers import MicrowavePressTeacher


def probe(config, seed, *, navigation=False, settle_servo_stand_off=None):
    adapter = make_environment(replace(config, cameras=()))
    snapshots = []
    try:
        if settle_servo_stand_off is not None:
            path = Path(__file__).with_name("check-kitchen-gr1-reset.py")
            spec = importlib.util.spec_from_file_location("gr1_reset_diagnostic", path)
            profile = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(profile)
            profile.use_stand_off(adapter, settle_servo_stand_off)
            profile.use_settle_servo(adapter)
        adapter.reset(seed)
        if config.robots == ("GR1FloatingBody",):
            teacher = (NavigatingDexterousMicrowaveTeacher if navigation else DexterousMicrowaveTeacher)(adapter)
        else:
            teacher = MicrowavePressTeacher(adapter)
        native, osc = adapter.env, teacher.controller
        sim = native.sim
        robot = native.robots[0]
        gripper_geoms = set(robot.gripper["right"].contact_geoms)
        for n in range(config.max_steps):
            action = teacher.action()
            result = adapter.step(action)
            if n % 20 == 0 or result.terminated or result.truncated:
                button = sim.data.geom_xpos[teacher.target_id].copy()
                tip = teacher._finger() if isinstance(teacher, DexterousMicrowaveTeacher) else osc.ref_pos.copy()
                contacts = []
                for contact in sim.data.contact[: sim.data.ncon]:
                    a, b = (sim.model.geom_id2name(i) for i in (contact.geom1, contact.geom2))
                    if a in gripper_geoms or b in gripper_geoms:
                        contacts.append([a, b])
                snapshots.append(
                    {
                        "step": n + 1,
                        "stage": teacher.stage,
                        "nav_ticks": getattr(teacher, "nav_ticks", 0),
                        "nav_remaining_m": (teacher.nav_distances[-1]
                                            if getattr(teacher, "nav_distances", []) else None),
                        "tip": tip.tolist(),
                        "button": button.tolist(),
                        "base_origin": osc.origin_pos.tolist(),
                        "relative_approach_error": (
                            osc.origin_ori.T @ (button + teacher.front * 0.16 - tip)
                        ).tolist(),
                        "rotation_error_rad": float(
                            np.linalg.norm(
                                Rotation.from_matrix(
                                    teacher.rotation @ osc.ref_ori_mat.T
                                ).as_rotvec()
                            )
                        ),
                        "contacts": contacts,
                        "command": action.tolist(),
                    }
                )
            if result.terminated or result.truncated:
                break
        return {"seed": seed, "success": result.success, "steps": n + 1,
                "settle_servo_stand_off_m": settle_servo_stand_off, "samples": snapshots}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--body", choices=("PandaOmron", "GR1FloatingBody"), default="PandaOmron")
    parser.add_argument("--split", choices=("training", "evaluation", "all"), default="evaluation")
    parser.add_argument("--navigation", action="store_true")
    parser.add_argument("--settle-servo-stand-off", type=float)
    args = parser.parse_args()
    if args.settle_servo_stand_off is not None and (
        args.body != "GR1FloatingBody" or not 0.0 <= args.settle_servo_stand_off <= 1.0
    ):
        raise ValueError("The diagnostic settle profile only applies a bounded stand-off to GR1")
    plan = json.loads(args.plan.read_text())
    result = []
    for group in plan["groups"]:
        if (
            (args.split != "all" and group["split"] != args.split)
            or group["config"]["task"] != "TurnOnMicrowave"
            or group["config"]["robots"] != [args.body]
        ):
            continue
        config = TaskConfig.from_dict(group["config"])
        for seed in plan["suite"]["seeds"]:
            row = {"group": group["id"], **probe(config, seed, navigation=args.navigation,
                                                  settle_servo_stand_off=args.settle_servo_stand_off)}
            result.append(row)
            print(group["id"], seed, row["success"], row["steps"], flush=True)
    if not result:
        raise ValueError("No matching body, split, and microwave groups in the plan")
    write_json(
        args.output,
        {"scope": "State-only evaluator diagnostics, not new confirmation", "episodes": result},
    )


if __name__ == "__main__":
    main()
