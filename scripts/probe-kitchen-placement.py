"""Expose native placement failure causes from a bounded set of reset attempts."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_tasks import register_tasks


class DiagnosticLimit(Exception):
    pass


def diagnose(raw, seed, limit):
    from robocasa.utils.errors import PlacementError

    config = replace(TaskConfig.from_dict(raw), cameras=())
    adapter = make_environment(config)
    failures = []
    previous = sys.gettrace()

    def capture(frame, event, argument):
        if event == "call":
            return capture if "/robocasa/utils/" in frame.f_code.co_filename else None
        if event == "exception" and isinstance(argument[1], PlacementError):
            kind, error, traceback = argument
            if traceback.tb_next is not None:
                return capture
            info = {"kind": kind.__name__, "message": str(error),
                    "function": frame.f_code.co_name, "file": Path(frame.f_code.co_filename).name}
            for key in ("fixture", "ref_fixture", "obj", "mj_obj", "object_name", "other_obj", "placed_obj_name"):
                value = frame.f_locals.get(key)
                name = value if isinstance(value, str) else getattr(value, "name", None)
                if name:
                    info[key] = name
            sampler = frame.f_locals.get("self")
            if getattr(sampler, "name", None):
                info["sampler"] = sampler.name
                info["excluded_reference_fixture"] = getattr(sampler, "reference_object", None)
            for axis in ("x_range", "y_range"):
                bounds = getattr(sampler, axis, None)
                if bounds is not None:
                    info[axis] = [float(extent) for extent in bounds]
            failures.append(info)
            if len(failures) >= limit:
                raise DiagnosticLimit
        return capture

    outcome = "reset_ok"
    snapshot = None
    try:
        sys.settrace(capture)
        adapter.reset(seed)
        native = adapter.env
        model, state = native.sim.model, native.sim.data
        object_roots = set(native.obj_body_id.values())
        penetrations = []
        for contact in state.contact[:state.ncon]:
            a, b = contact.geom1, contact.geom2
            if contact.dist < -.003 and (
                model.geom_bodyid[a] in object_roots or model.geom_bodyid[b] in object_roots
            ):
                penetrations.append({"geoms": [model.geom_id2name(a), model.geom_id2name(b)],
                                     "depth_m": float(-contact.dist)})
        snapshot = {"object_count": len(native.objects), "deep_object_contacts": penetrations,
                    "initial_native_success": bool(native._check_success())}
    except DiagnosticLimit:
        outcome = "diagnostic_limit"
    except Exception as error:
        outcome = f"{type(error).__name__}: {error}"
    finally:
        sys.settrace(previous)
        adapter.close()
    return {"outcome": outcome, "placement_failures": failures, "reset_snapshot": snapshot}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--task", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--attempts", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.attempts <= 15:
        parser.error("Bound the number of observed placement errors to 1–15")
    register_tasks()
    plan = json.loads(args.plan.read_text())
    rows = []
    for group in plan["groups"]:
        if group["config"]["task"] not in args.task:
            continue
        for seed in plan["suite"]["seeds"]:
            row = {"group": group["id"], "seed": seed, **diagnose(group["config"], seed, args.attempts)}
            rows.append(row)
            print(json.dumps(row), flush=True)
    if not rows:
        parser.error("No matching native task groups")
    write_json(args.output, {"scope": "Cause sampling from native reset errors, not success rate", "results": rows})


if __name__ == "__main__":
    main()
