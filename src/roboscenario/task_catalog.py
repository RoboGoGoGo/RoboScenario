"""List executable robot manipulation tasks. Use --diagnostics for the full test inventory."""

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
    from . import workspace
    from .asset_inputs import environment_names

    if isinstance(payload_kg, bool) or not isfinite(payload_kg) or payload_kg <= 0:
        raise ValueError("Expected a positive finite payload in kg")
    names = [*environment_names(), workspace.BENCH]
    if scene is not None and scene not in names:
        raise ValueError(f"Unknown scene {scene!r}")
    result = dict(payload_kg=payload_kg, workspace=[], candidates=[])
    if not diagnostics:
        from .scene_trials import manipulation, manipulation_catalog

        for entry in manipulation_catalog():
            name = entry["id"]
            if scene is not None and scene != name:
                continue
            tasks = manipulation(name)["tasks"]
            for shelf in entry.get("fridge_shelves", {}):
                tasks.extend(manipulation(name, refrigerated=True, shelf=shelf)["tasks"])
            for foods in entry.get("food_sets", ()):
                tasks.extend(manipulation(name, ingredients=foods)["tasks"])
                tasks.extend(manipulation(name, ingredients=foods, mobile=True)["tasks"])
            for profile in sorted(set(entry.get("storage_goals", {}).values())):
                for pair in entry["storage_pairs"]:
                    tasks.extend(manipulation(name, ingredients=pair, transfer=profile)["tasks"])
            for pair in entry.get("stacked_pairs", ()):
                tasks.extend(manipulation(name, ingredients=pair, stacked=True)["tasks"])
            for pair in entry.get("shuttle_pairs", ()):
                tasks.extend(manipulation(name, ingredients=pair, two_way=True)["tasks"])
            for foods in entry.get("board_sets", ()):
                tasks.extend(
                    t
                    for t in manipulation(name, ingredients=foods, board=True)["tasks"]
                    if entry["board_goals"][t["id"]] == foods
                )
            for foods in entry.get("counter_sets", ()):
                tasks.extend(manipulation(name, ingredients=foods, bare=True)["tasks"])
            for task in tasks:
                result["workspace"].append(
                    dict(
                        scene=name,
                        task=task["id"],
                        control=task["controls"][0],
                        family="scara" if name == workspace.BENCH else "mobile_panda",
                        instruction=task["instruction"],
                    )
                )
        return result
    for name in names if scene is None else [scene]:
        for group, row in _scene_tasks(name, payload_kg):
            result[group].append(row)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", help="Limit workspace controllers and candidates to one scene")
    parser.add_argument(
        "--payload-kg", type=float, default=0.5, help="Mass limit for proposed lifts"
    )
    parser.add_argument(
        "--diagnostics", action="store_true", help="Show legacy tests and room candidates"
    )
    parser.add_argument("--json", action="store_true", help="Print every task as JSON")
    args = parser.parse_args(argv)
    try:
        data = catalog(scene=args.scene, payload_kg=args.payload_kg, diagnostics=args.diagnostics)
    except ValueError as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(data, indent=2, allow_nan=False))
        return 0
    for group, label in (
        ("workspace", "Workspace controllers"),
        ("candidates", "Candidates without a robot controller"),
    ):
        if not args.diagnostics and group == "candidates":
            continue
        rows = data[group]
        counts = Counter(row["family"] for row in rows)
        print(f"{label} ({len(rows)})", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if args.scene:
            for row in rows:
                print(" ", row["family"], row.get("task", row.get("component")), row["instruction"])
    if not args.scene:
        print("\nUse --scene NAME for one scene or --json for all bindings.")
    return 0
