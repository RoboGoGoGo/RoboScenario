"""Measure native Tiago drive response with matched starts and bounded commands."""

import argparse
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks
from roboscenario.parallel_press import ParallelJawDrawerTeacher


def body_profiles():
    source = Path(__file__).with_name("probe-kitchen-parallel-body.py")
    spec = importlib.util.spec_from_file_location("kitchen_native_parallel_profiles", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pulse(config, seed, speed, profiles, expected=None, *, rolling=False):
    sim = make_environment(replace(config, robots=("Tiago",)))
    try:
        profiles.use_pgs(sim)
        profiles.use_wheel_floor_support(sim)
        profiles.use_drawer_stance(sim, open_handle=True)
        if rolling:
            profiles.use_rolling_floor_contacts(sim)
        initial = observation_hash(sim.reset(seed))
        if expected is not None and initial != expected:
            raise ValueError("Native drive pulse did not reproduce the declared public start")
        driver = ParallelJawDrawerTeacher(sim)
        first, _ = driver.base.get_base_pose()
        first = first.copy()
        axis = -driver.axis[:2].copy()
        actuators = driver.robot._ref_actuators_indexes_dict["base"]
        native = sim.env
        last, max_dist = first, 0.
        controls, forces = [], []
        for tick in range(22):
            pos, rotation = driver.base.get_base_pose()
            command = rotation.T @ np.r_[speed*axis, 0.]
            action = driver.composite.create_action_vector({**driver.fixed,
                                                            "base": [*command[:2], 0.]})
            result = sim.step(action)
            last = driver.base.get_base_pose()[0].copy()
            max_dist = max(max_dist, float(np.linalg.norm(last-first)))
            controls.append(native.sim.data.ctrl[actuators].tolist())
            forces.append(native.sim.data.actuator_force[actuators].tolist())
            if result.terminated or result.truncated or max_dist >= .105:
                break
        return {"drive_strength": speed, "start_sha256": initial, "ticks": tick+1,
                "actuator_controls_max": np.abs(controls).max(0).tolist(),
                "actuator_forces_max": np.abs(forces).max(0).tolist(),
                "displacement_m": (last-first).tolist(), "max_displacement_m": max_dist,
                "toward_drawer_m": float((last-first)[:2] @ axis)}
    finally:
        sim.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--room", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rolling-floor-contacts", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    [group] = [g for g in plan["groups"] if g["room"] == args.room and g["config"]["task"] == STATION_CLOSE_TASK]
    config = TaskConfig.from_dict(group["config"])
    register_tasks()
    profiles, checks, initial = body_profiles(), [], None
    for strength in (.28, .42, .56, .70):
        row = pulse(config, args.seed, strength, profiles, expected=initial, rolling=args.rolling_floor_contacts)
        initial = row["start_sha256"]
        checks.append(row)
        print(json.dumps(row), flush=True)
    write_json(args.output, {"scope": "Native drive pulses only, not task completions", "room": args.room,
                             "rolling_floor_contacts": args.rolling_floor_contacts,
                             "seed": args.seed, "checks": checks})


if __name__ == "__main__":
    main()
