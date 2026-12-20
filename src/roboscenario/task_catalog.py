"""Discover Panda programs, workspace controllers and candidate room interactions."""

import argparse
import json
from collections import Counter
from math import isfinite

from . import panda_sort
from .panda_scene import _GOALS


def panda_tasks():
    """List distinct (profile, goal) pairs, counting the transfer subset only once."""
    for profile, asset in (
        ("sort", None),
        ("mug", "turbosquid_objects"),
        ("drawer", "white_cabinet.xml"),
    ):
        for goal, instruction in _GOALS[profile].items():
            if goal in ("hold", "still"):
                family = "hold"
            elif goal in panda_sort.ORDERED:
                family = "ordered"
            elif profile == "sort":
                action = goal.split("-")[1]
                family = action if action in ("lift", "return") else "transfer"
            else:
                family = profile
            yield dict(
                task=profile,
                goal=goal,
                instruction=instruction,
                family=family,
                asset=asset,
                reserved_in_example=goal == panda_sort.RESERVED,
                steps=panda_sort.horizon(goal),
            )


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


def catalog(*, scene=None, payload_kg=0.5):
    from . import workspace
    from .asset_inputs import environment_names

    if isinstance(payload_kg, bool) or not isfinite(payload_kg) or payload_kg <= 0:
        raise ValueError("Expected a positive finite payload in kg")
    names = [*environment_names(), workspace.BENCH]
    if scene is not None and scene not in names:
        raise ValueError(f"Unknown scene {scene!r}")
    result = dict(payload_kg=payload_kg, panda=list(panda_tasks()), workspace=[], candidates=[])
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
    parser.add_argument("--json", action="store_true", help="Print every task as JSON")
    args = parser.parse_args(argv)
    try:
        data = catalog(scene=args.scene, payload_kg=args.payload_kg)
    except ValueError as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(data, indent=2, allow_nan=False))
        return 0
    print("Panda programs    --task    --goal")
    for row in data["panda"]:
        note = " (reserved in example)" if row["reserved_in_example"] else ""
        print(f"  {row['family']:15} {row['task']:9} {row['goal']:30} {row['instruction']}{note}")
    print("Mug and drawer programs require local LIBERO assets.")
    for group, label in (
        ("workspace", "Workspace controllers"),
        ("candidates", "Candidates without a robot controller"),
    ):
        rows = data[group]
        counts = Counter(row["family"] for row in rows)
        print(f"\n{label} ({len(rows)})", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if args.scene:
            for row in rows:
                print(" ", row["family"], row.get("task", row.get("component")), row["instruction"])
    if not args.scene:
        print("\nUse --scene NAME for one scene or --json for all bindings.")
    return 0
