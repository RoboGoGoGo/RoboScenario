"""List executable robot manipulation tasks. Use --diagnostics for the Home Kitchen test inventory."""

import argparse
import json
from collections import Counter
from math import isfinite


def _scene_tasks(name, payload_kg):
    """Use the workspace's actual controller bindings, including its default inspection target."""
    from . import mobile, scene_trials, workspace
    from .asset_room import from_environment

    room = None if name == workspace.BENCH else from_environment(name, payload_kg=payload_kg)
    lanes = {lane.robot.name: lane for lane in mobile.lanes(room)} if room else {}
    powered = set()
    for task in scene_trials.describe(name)["tasks"]:
        family = task["kind"]
        spec = dict(scene=name, task=task["id"], control="reference")
        subject, goal = task["subject"], task["goal"]
        if family == "arm":
            family = "scara"
            instruction = task["instruction"]
        elif family == "mobile":
            instruction = lanes[subject].instruction(goal)
        elif family == "inspection":
            spec.update(control="track", mount="left", target=task["target"])
            instruction = scene_trials.inspection_instruction(task["target"])
        elif "operator" in task:
            spec.update(control="push")
            family = "roller"
            instruction = scene_trials.roller_instruction(subject)
            powered.add(task["id"])
        else:
            spec.update(control="follow", mount="front")
            family = "tracking"
            instruction = scene_trials.tracking_instruction(subject, goal)
        yield "workspace", dict(**spec, family=family, instruction=instruction)
    if room:
        for spec in room.tasks:
            if spec.component not in powered:
                yield (
                    "candidates",
                    dict(
                        scene=name,
                        component=spec.component,
                        family="lift" if spec.field == "position" else "joint",
                        instruction=spec.description,
                        field="position_z" if spec.field == "position" else spec.field,
                        threshold=spec.goal,
                        unit=spec.unit or "m",
                    ),
                )


def catalog(*, scene=None, payload_kg=0.5, diagnostics=False):
    from . import HOME
    from .shuffle import KITCHENS

    if isinstance(payload_kg, bool) or not isfinite(payload_kg) or payload_kg <= 0:
        raise ValueError("Expected a positive finite payload in kg")
    if scene is not None and scene not in ((HOME,) if diagnostics else KITCHENS):
        raise ValueError(f"Unknown scene {scene!r}")
    result = dict(payload_kg=payload_kg, workspace=[], candidates=[])
    if diagnostics:
        for group, row in _scene_tasks(HOME, payload_kg):
            result[group].append(row)
    else:
        from .tasks import PLANNED
        from .tasks import catalog as actions

        return dict(
            kitchens=[scene] if scene else list(KITCHENS),
            actions=actions(),
            planned=[task.describe() for task in PLANNED],
        )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", help="Limit workspace controllers and candidates to one scene")
    parser.add_argument(
        "--payload-kg", type=float, default=0.5, help="Mass limit for proposed lifts"
    )
    parser.add_argument(
        "--diagnostics", action="store_true", help="Show Home Kitchen diagnostics and candidates"
    )
    parser.add_argument("--json", action="store_true", help="Print every task as JSON")
    parser.add_argument("--steps", type=int, help="Only tasks with this many ordered goals")
    args = parser.parse_args(argv)
    if args.steps is not None and (args.diagnostics or args.steps < 1):
        parser.error("--steps requires a positive task step count and excludes diagnostics")
    try:
        data = catalog(scene=args.scene, payload_kg=args.payload_kg, diagnostics=args.diagnostics)
    except ValueError as error:
        parser.error(str(error))
    if args.steps is not None:
        for key in ("actions", "planned"):
            data[key] = [row for row in data[key] if row["step_count"] == args.steps]
    if args.json:
        print(json.dumps(data, indent=2, allow_nan=False))
        return 0
    if not args.diagnostics:
        print("Kitchens", ", ".join(data["kitchens"]))
        print("./roboscenario task ACTION [OBJECT] [--seed N]")
        for group in ("actions", "planned"):
            if group == "planned" and data[group]:
                print("Planned tasks without controllers")
            for action in sorted(data[group], key=lambda row: row["step_count"]):
                n = action["step_count"]
                objects = ", ".join(t["key"] for t in action["targets"])
                print(
                    f"  {n} step{'s' if n != 1 else ''}  {action['action']}  {action['label']} ({objects})"
                )
                if n > 1:
                    for i, step in enumerate(action["task_steps"], 1):
                        print(f"    {i}. {step}")
        return 0
    for group, label in (
        ("workspace", "Workspace controllers"),
        ("candidates", "Candidates without a robot controller"),
    ):
        rows = data[group]
        counts = Counter(row["family"] for row in rows)
        print(f"{label} ({len(rows)})", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if args.scene:
            for row in rows:
                print(" ", row["family"], row.get("task", row.get("component")), row["instruction"])
    if not args.scene:
        print("\nUse --scene NAME for one scene or --json for all bindings.")
    return 0
