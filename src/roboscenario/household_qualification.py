"""Retain per-asset native robot outcomes across rooms, goals and reset seeds."""

import argparse
import json
import shutil
import signal
from pathlib import Path

from .domestic_model import ROOMS, build
from .generate import write_json
from .household_robot import revision, task_config
from .household_tasks import MOVE_KINDS
from .household_trials import run_trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("audit", "render"), default="audit")
    parser.add_argument("--rooms", choices=tuple(ROOMS), nargs="+", default=list(ROOMS))
    parser.add_argument(
        "--goals",
        choices=("recommended", "lift", "move", "open", "close"),
        nargs="+",
        default=["recommended"],
    )
    parser.add_argument(
        "--seeds", type=int, nargs="+", help="Defaults to each room's three authored reset seeds"
    )
    parser.add_argument(
        "--assets", nargs="+", help="Optional asset IDs; defaults to every loose asset"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds and (
        len(args.seeds) > 20
        or len(set(args.seeds)) != len(args.seeds)
        or any(not 0 <= s < 2**32 for s in args.seeds)
    ):
        parser.error("Use one to twenty distinct nonnegative reset seeds")
    if args.assets and set(args.assets) - {
        p["id"] for room in args.rooms for p in [*ROOMS[room]["props"], *build(room)[1]]
    }:
        parser.error("Choose asset IDs from the selected rooms")
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(__file__, args.output / "campaign_source.py")
    pinned = revision()
    rows, blocked, cases = [], [], []
    stopped = False
    source_changed = False

    def stop(signum, frame):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    for room in dict.fromkeys(args.rooms):
        for fixture in build(room)[1]:
            if not fixture.get("joint") or args.assets and fixture["id"] not in args.assets:
                continue
            for goal in dict.fromkeys(g for g in args.goals if g in ("open", "close")):
                for seed in args.seeds or ROOMS[room]["seeds"]:
                    cases.append((room, fixture["id"], goal, seed))
        for spec in ROOMS[room]["props"]:
            if not any(g in ("recommended", "lift", "move") for g in args.goals):
                continue
            if args.assets and spec["id"] not in args.assets:
                continue
            if spec.get("gate"):
                blocked.append(
                    dict(
                        room=room,
                        asset=spec["id"],
                        reason="Combined robot storage opening and object retrieval is not qualified",
                        gate=spec["gate"],
                    )
                )
                continue
            goals = (
                ["move" if spec["kind"] in MOVE_KINDS else "lift"]
                if "recommended" in args.goals
                else []
            )
            goals.extend(goal for goal in args.goals if goal in ("lift", "move"))
            for goal in dict.fromkeys(goals):
                for seed in args.seeds or ROOMS[room]["seeds"]:
                    cases.append((room, spec["id"], goal, seed))

    def save():
        summary = dict(
            schema="roboscenario-household-assets-qualification-v1",
            task_revision=pinned,
            results=rows,
            blocked=blocked,
            requested_trials=len(cases),
            trials=len(rows),
            complete=len(rows) == len(cases) and not stopped and not source_changed,
            cancelled=stopped,
            source_changed=source_changed,
            passed=bool(rows)
            and not blocked
            and len(rows) == len(cases)
            and all(r["passed"] for r in rows)
            and not stopped
            and not source_changed,
            successes=sum(r["passed"] for r in rows),
            physics_errors=sum(r.get("physics_valid") is False and "error" not in r for r in rows),
            runtime_errors=sum("error" in r for r in rows),
            scope="Scripted privileged-state Panda interaction from collision-checked stationary setups. Per-goal outcomes stay separate; a move pass does not establish pickup competence.",
        )
        write_json(args.output / "summary.json", summary)
        return summary

    summary = save()
    for room, asset, goal, seed in cases:
        if stopped:
            break
        if revision() != pinned:
            source_changed = True
            break
        folder = args.output / room / asset / goal / f"seed-{seed}"
        try:
            receipt = run_trial(
                task_config(
                    room, asset, goal, cameras=("manipulation",) if args.mode == "render" else ()
                ),
                seed,
                folder,
                cancelled=lambda: stopped,
            )
            row = {
                key: receipt[key]
                for key in (
                    "passed",
                    "physics_valid",
                    "steps",
                    "grasp_passed",
                    "lift_passed",
                    "move_passed",
                    "move_progress_m",
                    "peak_lift_m",
                    "wall_seconds",
                    "end_reason",
                )
            }
            if goal in ("open", "close"):
                row.update(
                    {
                        key: receipt[key]
                        for key in (
                            "fixture_passed",
                            "fixture_fraction",
                            "fixture_travel",
                            "fixture_unit",
                        )
                    }
                )
        except Exception as error:
            row = dict(passed=False, physics_valid=False, error=str(error))
        row.update(
            room=room,
            asset=asset,
            goal=goal,
            seed=seed,
            artifact=str(folder.relative_to(args.output)),
        )
        rows.append(row)
        summary = save()
        print(json.dumps(row), flush=True)
    summary = save()
    return (
        130
        if stopped
        else 2
        if source_changed or summary["physics_errors"] or summary["runtime_errors"]
        else 0
        if summary["passed"]
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
