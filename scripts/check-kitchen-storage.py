"""Verify storage task predicates using seeded native scenes and controlled states."""

import argparse
import json
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import (
    HORIZONS,
    STATION_CLOSE_TASK,
    STATION_MUG_TASK,
    closed,
    register_tasks,
)


def set_position(native, name, xyz):
    obj = native.objects[name]
    native.sim.data.set_joint_qpos(obj.joints[0], np.r_[xyz, 1., 0., 0., 0.])
    native.sim.forward()


def destination_candidates(native):
    if not native.fetch:
        native._storage.update_state(native)
        for p0, px, py, pz in native._storage.get_int_sites(relative=False).values():
            for level in (0.5, 0.30, 0.65):
                yield p0 + (px - p0 + py - p0) * 0.5 + (pz - p0) * level
    else:
        name = "distr_counter" if native.fixture_role == "cab" else "distr"
        xyz = native.sim.data.body_xpos[native.obj_body_id[name]].copy()
        set_position(native, name, [0., 0., 8.])
        for delta in np.linspace(-0.1, 0.1, 101):
            yield xyz + [0., 0., delta]


def check(config, seed):
    from robocasa.environments.kitchen.atomic.kitchen_pick_place import (
        PickPlaceCabinetToCounter,
        PickPlaceCounterToCabinet,
        PickPlaceCounterToDrawer,
        PickPlaceDrawerToCounter,
    )

    adapter = make_environment(TaskConfig.from_dict(config))
    try:
        adapter.reset(seed)
        native = adapter.env
        initial_closed = closed(native._storage.get_door_state(native))
        initial_failed = not native._check_success()
        base = {
            (False, "cab"): PickPlaceCounterToCabinet,
            (False, "drawer"): PickPlaceCounterToDrawer,
            (True, "cab"): PickPlaceCabinetToCounter,
            (True, "drawer"): PickPlaceDrawerToCounter,
        }[native.fetch, native.fixture_role]

        native._storage.close_door(native)
        native.sim.forward()
        empty_closed_failed = not native._check_success()
        correct_closed_passed = False
        goal_positions = list(destination_candidates(native))
        for xyz in goal_positions:
            set_position(native, "obj", xyz)
            if native._check_success():
                correct_closed_passed = True
                break

        native._storage.set_door_state(0.8, 0.8, native)
        native.sim.forward()
        if native.fetch:
            still_placed = base._check_success(native)
        else:
            still_placed = False
            for xyz in destination_candidates(native):
                set_position(native, "obj", xyz)
                if base._check_success(native):
                    still_placed = True
                    break
        return {
            "initial_closure_matches_task": initial_closed == native.start_closed,
            "initial_failed": initial_failed,
            "wrong_destination_closed_failed": empty_closed_failed,
            "correct_destination_closed_passed": correct_closed_passed,
            "correct_destination_open_failed": bool(still_placed and not native._check_success()),
        }
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    register_tasks()
    rows = []
    for group in plan["groups"]:
        task = group["config"]["task"]
        if task not in HORIZONS or task in (STATION_CLOSE_TASK, STATION_MUG_TASK):
            continue
        for seed in plan["suite"]["seeds"]:
            try:
                checks = check(group["config"], seed)
                row = {"checks": checks, "passed": all(checks.values())}
            except Exception as error:  # Preserve the whole scheduled scorer matrix.
                row = {"error": f"{type(error).__name__}: {error}", "passed": False}
            rows.append({"group": group["id"], "seed": seed, **row})
            print(json.dumps(rows[-1]), flush=True)
    if not rows:
        raise ValueError("Plan has no authored storage programs")
    write_json(args.output, {"scope": "Scorer-only state tests, not robot demonstrations",
                             "passed": sum(row["passed"] for row in rows), "results": rows})
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
