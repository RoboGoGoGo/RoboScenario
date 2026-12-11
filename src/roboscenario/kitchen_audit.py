"""Verify a kitchen run against its frozen scenario and native archives."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .kitchen import PLAN, digest, file_hash


def observation_hash(obs):
    proof = hashlib.sha256(obs.state.tobytes())
    for name, image in sorted(obs.images.items()):
        proof.update(name.encode())
        proof.update(image.tobytes())
    return proof.hexdigest()


def checkpoint_identity(path):
    model = json.loads((path / "checkpoint.json").read_text())
    if model["schema"] != "robopolicy-kitchen-bc-v1":
        raise ValueError("Expected a kitchen behavior-cloning checkpoint")
    checksum = file_hash(path / "model.safetensors")
    if checksum != model["weights_sha256"]:
        raise ValueError("Checkpoint weights changed")
    sources = model["provenance"]["kept"]
    declared = {row["sha256"] for row in sources}
    fit = set(model["split"]["train"])
    validation = set(model["split"]["offline_layout_holdout"])
    if (not fit or not validation or len(sources) != len(declared)
            or (fit & validation) or (fit | validation) != declared):
        raise ValueError("Checkpoint fit, validation and provenance disagree")
    fit_layouts = {row["layout"] for row in sources if row["sha256"] in fit}
    validation_layouts = {row["layout"] for row in sources if row["sha256"] in validation}
    if fit_layouts & validation_layouts or validation_layouts != set(model["validation_layouts"]):
        raise ValueError("Checkpoint fit and validation do not hold out entire floor plans")
    inherited = model.get("initialized_from", {})
    return {"weights_sha256": checksum,
            "seen_layouts": fit_layouts | validation_layouts | set(inherited.get("source_layouts",())),
            "source_seeds": {row["seed"] for row in sources} | set(inherited.get("source_seeds",())),
            "seen_styles": {row["style"] for row in sources} | set(inherited.get("source_styles",()))}


def audit(directory, *, split="all", checkpoint=None, heldout_styles=False):
    from robogogogo.workbench.episodes import Episode

    root = Path(directory).resolve()
    plan = json.loads((root / "plan.json").read_text())
    summary = json.loads((root / "summary.json").read_text())
    if plan.get("schema") != PLAN or summary.get("schema") != "roboscenario-kitchen-run-v1":
        raise ValueError("Expected a native kitchen suite and run summary")
    if digest(plan) != summary.get("plan_sha256"):
        raise ValueError("Summary and plan hashes disagree")
    expected = {
        (group["id"], seed): group
        for group in plan["groups"]
        if split == "all" or group["split"] == split
        for seed in plan["suite"]["seeds"]
    }
    seen, archives = set(), set()
    counts = Counter()
    by_task = {}
    cap = summary["horizon_cap"]
    identity = checkpoint_identity(checkpoint) if checkpoint is not None else None
    if heldout_styles and identity is None:
        raise ValueError("Held-out style verification needs a frozen checkpoint")
    if identity and (summary["policy"] != "process" or cap is not None or split != "evaluation"):
        raise ValueError("Checkpoint qualification needs a full-horizon, evaluation-only process-policy run")
    cases = set()
    for row in summary["episodes"]:
        case = row["group"], row["seed"]
        if case not in expected or case in seen:
            raise ValueError(f"Unexpected or duplicate episode {case}")
        seen.add(case)
        group = expected[case]
        reference = group["config"]
        task_counts = by_task.setdefault(reference["task"], {
            "episodes": 0, "recordings": 0, "execution_errors": 0, "successes": 0,
        })
        task_counts["episodes"] += 1
        layout, style = reference["kwargs"]["layout_and_style_ids"][0]
        if row["room"] != group["room"] or row["split"] != group["split"]:
            raise ValueError(f"Episode split or room changed in {case}")
        if identity:
            frozen_case = (layout, style, row["seed"], reference["task"], tuple(reference["robots"]))
            if (frozen_case in cases or layout in identity["seen_layouts"]
                    or row["seed"] in identity["source_seeds"]
                    or (heldout_styles and style in identity["seen_styles"])):
                raise ValueError(f"Duplicate or non-held-out condition for {case}")
            cases.add(frozen_case)
        receipt = row["archive_receipt"]
        if row["error"] is not None:
            counts["execution_errors"] += 1
            task_counts["execution_errors"] += 1
            continue
        if not receipt:
            raise ValueError(f"Missing native archive receipt for {case}")
        archive = (root / receipt["archive"]).resolve()
        if not archive.is_relative_to(root) or archive in archives:
            raise ValueError(f"Invalid or reused archive for {case}")
        archives.add(archive)
        if file_hash(archive) != receipt["sha256"]:
            raise ValueError(f"Changed archive for {case}")
        episode = Episode(archive)
        actual = episode.spec.config
        expected_horizon = (
            reference["max_steps"] if cap is None else min(cap, reference["max_steps"])
        )
        blueprint = reference["kwargs"].get("room_blueprint")
        metadata = episode.spec.task_metadata
        outcome = episode.summary()["success"]
        if (
            actual.task != reference["task"]
            or actual.max_steps != expected_horizon
            or actual.robots != tuple(reference["robots"])
            or actual.cameras != tuple(reference["cameras"])
            or actual.camera_size != tuple(reference["camera_size"])
            or actual.control_hz != reference["control_hz"]
            or actual.kwargs != reference["kwargs"]
            or metadata.get("privileged_state")
            or metadata["layout_id"] != layout
            or metadata["style_id"] != style
            or (blueprint is not None and metadata.get("room_blueprint_sha256") != blueprint["sha256"])
            or (blueprint is not None and blueprint.get("dressing_sha256") is not None
                and metadata.get("room_dressing_sha256") != blueprint["dressing_sha256"])
            or (blueprint is not None and blueprint.get("drawer_hardware_sha256") is not None
                and metadata.get("drawer_hardware_sha256") != blueprint["drawer_hardware_sha256"])
            or episode.manifest["seed"] != row["seed"]
            or episode.steps != row["steps"]
            or episode.steps != receipt["steps"]
            or outcome is not row["success"]
        ):
            raise ValueError(f"Native episode disagrees with its planned contract for {case}")
        if identity is not None:
            runtime = episode.manifest["policy"]["runtime"]
            if (runtime.get("weights_sha256") != identity["weights_sha256"]
                    or runtime.get("uses_privileged_state") is not False
                    or runtime.get("uses_instruction") is not True):
                raise ValueError(f"Checkpoint identity or held-out condition mismatch for {case}")
        counts["recordings"] += 1
        counts["successes"] += outcome is True
        task_counts["recordings"] += 1
        task_counts["successes"] += outcome is True
    if seen != expected.keys():
        raise ValueError(f"Missing {len(expected) - len(seen)} planned episodes")
    return {
        "scope": "Recorded native suite integrity, not a learned-policy comparison",
        "plan_sha256": summary["plan_sha256"],
        "groups": len({case[0] for case in seen}),
        "episodes": len(seen),
        "recordings": counts["recordings"],
        "execution_errors": counts["execution_errors"],
        "successes": counts["successes"],
        "native_horizons": cap is None,
        "horizon_cap": cap,
        "by_task": by_task,
        **({
            "weights_sha256": identity["weights_sha256"],
            "distinct_evaluation_layouts": sorted({row[0] for row in cases}),
            "distinct_evaluation_styles": sorted({row[1] for row in cases}),
            "heldout_styles_verified": heldout_styles,
            "scored_cases": sorted(cases),
        } if identity is not None else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="+")
    parser.add_argument("--split", choices=("training", "evaluation", "all"), default="all")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--heldout-styles", action="store_true")
    args = parser.parse_args()
    verified = [audit(path, split=args.split, checkpoint=args.checkpoint, heldout_styles=args.heldout_styles)
                for path in args.run]
    if len(verified) == 1:
        result = verified[0]
    elif args.checkpoint:
        rows = [row for audit_result in verified for row in audit_result["scored_cases"]]
        if len(rows) != len(set(rows)):
            raise ValueError("A case was repeated between checkpoint evaluation runs")
        result = {
            "weights_sha256": verified[0]["weights_sha256"],
            "distinct_evaluation_layouts": sorted({row[0] for row in rows}),
            "runs": verified,
            **{key: sum(part[key] for part in verified) for key in
               ("episodes", "recordings", "execution_errors", "successes")},
        }
    else:
        parser.error("Supply --checkpoint to combine multiple audited evaluation runs")
    print(json.dumps(result, indent=2))
    return 1 if result["execution_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
