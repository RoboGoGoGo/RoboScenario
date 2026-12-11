"""Verify completed station campaigns against their locked plans and native archives."""

import argparse
import json
from pathlib import Path

from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import PLAN, digest, file_hash
from roboscenario.kitchen_stages import verify_stages
from roboscenario.kitchen_tasks import (
    STATION_BREADBOX_TASK,
    STATION_CLOSE_TASK,
    STATION_DRAWER_MICROWAVE_TASK,
    STATION_MUG_TASK,
    STATION_OPEN_TASK,
    STATION_PANTRY_CLOSE_TASK,
    STATION_PANTRY_TASK,
    STATION_TRANSFER_CLOSE_TASK,
)

SUPPORTED_TASKS = (STATION_CLOSE_TASK, STATION_MUG_TASK, STATION_TRANSFER_CLOSE_TASK, STATION_BREADBOX_TASK,
                   STATION_DRAWER_MICROWAVE_TASK, STATION_PANTRY_TASK, STATION_PANTRY_CLOSE_TASK, STATION_OPEN_TASK,
                   "TurnOnMicrowave", "TurnOffMicrowave")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read_json(path):
    return json.loads(path.read_text())


def audit_campaign(root, task=STATION_CLOSE_TASK):
    plan = read_json(root / "plan.json")
    summary = read_json(root / "summary.json")
    require(plan.get("schema") == PLAN, f"Wrong plan type in {root}")
    require(summary["plan_sha256"] == digest(plan), f"Plan hash mismatch in {root}")
    generation_file = root / "generation.json"
    generation = read_json(generation_file) if generation_file.exists() else None
    teacher = summary["teacher"]
    original = {room["name"] for split in ("training", "evaluation")
                for room in plan["suite"][f"{split}_rooms"] if "authored_envelope" in room}
    require(teacher["runtime"]["uses_privileged_state"] is True, f"Wrong teacher in {root}")
    groups = [g for g in plan["groups"] if g["config"]["task"] == task
              and g["config"]["robots"] == ["PandaOmron"]]
    if generation is not None:
        require(generation["plan_sha256"] == summary["plan_sha256"] and
                generation["teacher"] == teacher, f"Generation description changed in {root}")
        groups = [g for g in groups if
                  (generation["split"] == "all" or generation["split"] == g["split"])
                  and (not generation["rooms"] or g["room"] in generation["rooms"])]
    cases = {f"{g['id']}-seed-{seed}": (g, seed) for g in groups for seed in plan["suite"]["seeds"]}
    require(bool(cases), f"No station cases in {root}")
    if generation is not None:
        require(len(generation["cases"]) == len(cases) and set(generation["cases"]) == set(cases),
                f"Scheduled case list mismatch in {root}")
    results = {f"{r['group']}-seed-{r['seed']}": r for r in summary["episodes"]}
    require(len(results) == len(summary["episodes"]) and set(results) == set(cases) and
            summary.get("pending", 0) == 0, f"Missing or duplicate cases in {root}")

    rows = []
    for name, (group, seed) in cases.items():
        row = results[name]
        require(read_json(root / f"{name}.json") == row, f"Case receipt mismatch for {name}")
        require(row["room"] == group["room"] and row["split"] == group["split"],
                f"Room identity mismatch for {name}")
        config = group["config"]
        kwargs = config["kwargs"]
        [(layout, style)] = kwargs["layout_and_style_ids"]
        blueprint = kwargs["room_blueprint"]
        require(layout == blueprint["source_layout"] and
                blueprint["sha256"] == digest(blueprint["layout"]), f"Blueprint mismatch for {name}")
        kind = "original_envelope" if group["room"] in original else "imported_envelope"
        if task in (STATION_CLOSE_TASK, STATION_OPEN_TASK, STATION_DRAWER_MICROWAVE_TASK):
            require(kwargs["drawer_id"] == "drawers_prep_station_3" and
                    "prep_station" in blueprint["layout"], f"Authored drawer absent from {name}")
            if task == STATION_DRAWER_MICROWAVE_TASK:
                microwave = kwargs.get("microwave_id", "")
                require(microwave.startswith("microwave_") and microwave[10:] in blueprint["layout"],
                        f"Ordered appliance program lacks its own native microwave in {name}")
        elif task in (STATION_MUG_TASK, STATION_TRANSFER_CLOSE_TASK):
            target = kwargs.get("prep_counter_id", "")
            require(target.startswith("worktop_") and target[8:] in blueprint["layout"],
                    f"Authored worktop absent from {name}")
            if task == STATION_TRANSFER_CLOSE_TASK:
                require(kwargs.get("drawer_id") == f"drawers_{target[8:]}_3",
                        f"Ordered transfer lacks its own drawer in {name}")
        elif task == STATION_BREADBOX_TASK:
            require(kwargs.get("source_counter_id") == "worktop_source_bench" and "source_bench" in blueprint["layout"]
                    and kwargs.get("breadbox_preset", "").startswith("breadbox_")
                    and bool(plan.get("breadbox_source_sha256")), f"Original breadbox or support absent from {name}")
        elif task in (STATION_PANTRY_TASK,STATION_PANTRY_CLOSE_TASK):
            from roboscenario.kitchen_pantry import pantry_packages

            require(kwargs.get("source_counter_id") == "worktop_source_bench" and "source_bench" in blueprint["layout"]
                    and kwargs.get("prep_counter_id") == "worktop_prep_station" and "prep_station" in blueprint["layout"]
                    and kwargs.get("pantry_preset") in pantry_packages() and bool(plan.get("pantry_source_sha256")),
                    f"Original package or support absent from {name}")
            if task==STATION_PANTRY_CLOSE_TASK:
                require(kwargs.get("drawer_id")=="drawers_prep_station_3",f"Missing ordered package drawer in {name}")
        archive_name = row["archive"]
        if archive_name is not None:
            path = root / f"{name}.zip"
            require(archive_name == path.name and path.resolve().parent == root.resolve(),
                    f"Unexpected archive path for {name}")
            require(file_hash(path) == row["archive_sha256"], f"Archive hash mismatch for {name}")
            episode = Episode(path)
            measured = episode.summary()
            spec = episode.spec.to_dict()
            meta = spec["task_metadata"]
            observed_config = spec["config"]
            require(
                episode.manifest["seed"] == seed and episode.manifest["policy"] == teacher and
                digest({k: v for k, v in config.items() if k != "instruction"}) ==
                digest({k: v for k, v in observed_config.items() if k != "instruction"}),
                f"Recorded context mismatch for {name}",
            )
            require((meta["layout_id"], meta["style_id"], meta["room_blueprint_sha256"]) ==
                    (layout, style, blueprint["sha256"]), f"Recorded scene mismatch for {name}")
            if "appearance" in blueprint:
                require(meta.get("room_appearance_sha256") == blueprint["appearance_sha256"]
                        == digest(blueprint["appearance"]), f"Recorded material palette changed for {name}")
            if "drawer_hardware" in blueprint:
                require(meta.get("drawer_hardware_sha256")==blueprint["drawer_hardware_sha256"]
                        ==digest(blueprint["drawer_hardware"]), f"Recorded drawer hardware changed for {name}")
            require(measured["steps"] == row["steps"] and measured["success"] is row["success"],
                    f"Recorded outcome mismatch for {name}")
            if row.get("stages"):
                staged = row["stages"]
                sidecar = (root / staged["file"]).resolve()
                require(sidecar.is_relative_to(root.resolve()) and file_hash(sidecar) == staged["sha256"],
                        f"Stage labels changed for {name}")
                verify_stages(read_json(sidecar), task=task, archive_sha256=row["archive_sha256"], steps=row["steps"])
            if row["error"] is None:
                require(measured["terminated"] or measured["truncated"],
                        f"Incomplete task trajectory for {name}")
        else:
            require(row["error"] is not None, f"Missing archive with no reported error for {name}")
        rows.append({
            "case": name, "layout": layout, "style": style, "seed": seed, "room": row["room"],
            "split": row["split"], "blueprint_sha256": blueprint["sha256"], "scene_kind": kind,
            **({"appearance_sha256": blueprint["appearance_sha256"]} if "appearance" in blueprint else {}),
            **({"drawer_hardware_sha256":blueprint["drawer_hardware_sha256"]} if "drawer_hardware" in blueprint else {}),
            **({"pantry_preset":kwargs["pantry_preset"],"pantry_printed":kwargs.get("pantry_printed",False)}
               if task in (STATION_PANTRY_TASK,STATION_PANTRY_CLOSE_TASK) else {}),
            "archive": archive_name, "archive_sha256": row.get("archive_sha256"),
            "success": row["success"], "steps": row["steps"], "error": row["error"],
        })
    require(sum(r["error"] is not None for r in rows) == summary["errors"] and
            sum(r["archive"] is not None for r in rows) == summary["recordings"] and
            sum(solved(r) for r in rows) == summary["successes"] and
            summary.get("scheduled", len(rows)) == len(rows), f"Incorrect aggregate in {root}")
    return {"campaign": str(root), "plan_sha256": summary["plan_sha256"], "rows": rows}


def solved(row):
    return row["error"] is None and row["archive"] is not None and row["success"] is True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path, nargs="+")
    parser.add_argument("--task", choices=SUPPORTED_TASKS, default=STATION_CLOSE_TASK)
    parser.add_argument("--expect-layout-range", nargs=2, type=int, metavar=("FIRST", "LAST"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    campaigns = [audit_campaign(path, args.task) for path in args.campaign]
    rows = [row for campaign in campaigns for row in campaign["rows"]]
    identities = {(r["layout"],r["style"],r["blueprint_sha256"],r["seed"],r.get("appearance_sha256"),r.get("drawer_hardware_sha256"),
                   r.get("pantry_preset"),r.get("pantry_printed")) for r in rows}
    require(len(identities) == len(rows), "Duplicate layout, appearance, asset and seed evidence")
    successful = {r["layout"] for r in rows if solved(r)}
    attempted = {r["layout"] for r in rows}
    expectation = set()
    if args.expect_layout_range:
        first, last = args.expect_layout_range
        require(first <= last, "Invalid expected layout range")
        expectation = set(range(first, last + 1))
    report = {
        "scope": "Native task archives from privileged teachers, not learned policy results",
        "task": args.task,
        "attempts": len(rows), "successes": sum(map(solved, rows)),
        "errors": sum(r["error"] is not None for r in rows),
        "attempted_layouts": sorted(attempted), "successful_layouts": sorted(successful),
        "expected_missing_layouts": sorted(expectation - attempted),
        "expected_unsolved_layouts": sorted(expectation - successful),
        "distinct_layout_style_pairs": len({(r["layout"], r["style"]) for r in rows}),
        "by_split": {
            split: {"attempts": len(part), "successes": sum(map(solved, part))}
            for split in ("training", "evaluation")
            if (part := [r for r in rows if r["split"] == split])
        },
        "scene_kinds": sorted({r["scene_kind"] for r in rows}),
        "campaigns": campaigns,
    }
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(f"{report['successes']}/{report['attempts']} successes; {len(successful)} layouts")
    return 1 if expectation - successful else 0


if __name__ == "__main__":
    raise SystemExit(main())
