"""Build a local success-only dataset with a locked floor-plan split."""

import argparse
import json
from pathlib import Path

from .kitchen import PLAN, digest, file_hash, write_json
from .kitchen_stages import verify_stages


def collect_training(directories, *, combine_locked_suites=False):
    from robogogogo.workbench.contracts import TaskConfig
    from robogogogo.workbench.episodes import Episode
    from robogogogo.workbench.lerobot_export import dataset_contract

    planned, kept, all_cases = set(), [], set()
    omitted = {"failed_or_incomplete": 0, "evaluation": 0}
    contract = None
    selected = []
    sources = []
    global_layouts = {"training": set(), "evaluation": set()}
    for directory in directories:
        root = Path(directory).resolve()
        plan = json.loads((root / "plan.json").read_text())
        summary = json.loads((root / "summary.json").read_text())
        plan_hash = digest(plan)
        if plan.get("schema") != PLAN or summary.get("plan_sha256") != plan_hash:
            raise ValueError(f"Unrecognized or altered generation plan in {root}")
        if planned and plan_hash not in planned and not combine_locked_suites:
            raise ValueError("Dataset sources must share one frozen suite and layout split")
        planned.add(plan_hash)
        groups = {g["id"]: g for g in plan["groups"]}
        layouts = {
            split: {r["layout"] for r in plan["suite"][f"{split}_rooms"]}
            for split in ("training", "evaluation")
        }
        if layouts["training"] & layouts["evaluation"]:
            raise ValueError("The planned holdout contains a training floor plan")
        for split in layouts:
            global_layouts[split].update(layouts[split])
        overlap = global_layouts["training"] & global_layouts["evaluation"]
        if overlap:
            raise ValueError(f"Floor plans cross suite training and evaluation splits: {sorted(overlap)}")
        sources.append((root, plan, summary, groups, layouts, plan_hash))
    for root, plan, summary, groups, layouts, plan_hash in sources:
        if len(summary["episodes"]) == 0 or summary["successes"] != sum(
            r["success"] is True and r["error"] is None for r in summary["episodes"]
        ):
            raise ValueError(f"Generation counts disagree with episode ledger {root}")
        seeds = set(plan["suite"]["seeds"])
        for row in summary["episodes"]:
            group = groups[row["group"]]
            case = (row["group"], row["seed"])
            split = group["split"]
            if (case in all_cases or row["seed"] not in seeds or row["split"] != split
                    or row["room"] != group["room"]):
                raise ValueError(f"Duplicate or changed episode identity {case}")
            all_cases.add(case)
            if split != "training":
                omitted["evaluation"] += 1
                continue
            if row["error"] is not None or row["success"] is not True or not row["archive"]:
                omitted["failed_or_incomplete"] += 1
                continue
            archive = (root / row["archive"]).resolve()
            if not archive.is_relative_to(root) or file_hash(archive) != row["archive_sha256"]:
                raise ValueError(f"Episode archive does not match its recorded bytes for {case}")
            episode = Episode(archive)
            stages = None
            if row.get("stages") is not None:
                declared = row["stages"]
                sidecar = (root / declared["file"]).resolve()
                if not sidecar.is_relative_to(root) or file_hash(sidecar) != declared["sha256"]:
                    raise ValueError(f"Teacher stage sidecar changed for {case}")
                stages = verify_stages(json.loads(sidecar.read_text()), task=episode.spec.config.task,
                                       archive_sha256=row["archive_sha256"], steps=episode.steps)
            if row.get("student_prefix") is not None:
                prefix = (root / row["student_prefix"]).resolve()
                if (not prefix.is_relative_to(root) or file_hash(prefix) != row["student_prefix_sha256"]
                        or episode.manifest["policy"]["runtime"].get("student_prefix_sha256")
                        != row["student_prefix_sha256"]):
                    raise ValueError(f"Recovery prefix receipt changed for {case}")
            config = episode.spec.config.to_dict()
            reference = group["config"]
            reference_contract = TaskConfig.from_dict(reference).to_dict()
            layout, style = reference["kwargs"]["layout_and_style_ids"][0]
            metadata = episode.spec.task_metadata
            if (
                any(config[key] != reference_contract[key] for key in config if key != "instruction")
                or episode.summary()["success"] is not True
                or episode.steps != row["steps"]
                or episode.manifest["seed"] != row["seed"]
                or layout not in layouts["training"]
                or metadata.get("layout_id") != layout
                or metadata.get("style_id") != style
                or metadata.get("privileged_state")
                or not episode.spec.camera_shapes
            ):
                raise ValueError(f"Episode diverges from its planned public training contract for {case}")
            current = dataset_contract(episode.spec)
            if contract is not None and current != contract:
                raise ValueError("Export distinct bodies and public observation contracts separately")
            contract = current
            kept.append(archive)
            selected.append({"group": row["group"], "seed": row["seed"], "layout": layout,
                             "style": style, "steps": episode.steps, "sha256": row["archive_sha256"],
                             **({"stage_sha256": row["stages"]["sha256"], "stage_count": len(stages)}
                                if stages is not None else {}),
                             **({"student_prefix_sha256": row["student_prefix_sha256"]}
                                if row.get("student_prefix") is not None else {}),
                             **({"plan_sha256": plan_hash} if combine_locked_suites else {})})
    if not kept:
        raise ValueError("No verified successful training episodes")
    provenance = {"plan_sha256": next(iter(planned)) if len(planned) == 1 else None,
                  "scheduled_source_cases": len(all_cases), "kept": selected, "omitted": omitted}
    if combine_locked_suites:
        provenance["plan_sha256s"] = sorted(planned)
        provenance["layout_roles"] = {split: sorted(ids) for split, ids in global_layouts.items()}
    return kept, provenance


def main():
    from robogogogo.workbench.lerobot_export import export_dataset

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repo-id", default="local/roboscenario-kitchen")
    parser.add_argument("--combine-locked-suites", action="store_true")
    args = parser.parse_args()
    archives, eligibility = collect_training(args.runs, combine_locked_suites=args.combine_locked_suites)
    result = export_dataset(archives, args.output, repo_id=args.repo_id)
    write_json(args.output / "kitchen-selection.json", eligibility)
    print(json.dumps({**result, "omitted": eligibility["omitted"]}, indent=2))


if __name__ == "__main__":
    main()
