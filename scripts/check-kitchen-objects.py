"""Audit installed native object-instance partitions and sampled object identity."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

from robocasa.models import assets_root
from robocasa.models.objects import kitchen_object_utils as native_objects
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import file_hash, write_json


def identity(model):
    path = Path(model).resolve()
    return path.parent.relative_to(Path(assets_root).resolve() / "objects").as_posix()


def catalog():
    choices = {"pretrain": set(), "target": set()}
    missing, empty = [], []
    for category, registries in native_objects.OBJ_CATEGORIES.items():
        counts = Counter()
        for registry in ("objaverse", "lightwheel"):
            if registry not in registries:
                continue
            models = registries[registry].mjcf_paths
            cut = max(len(models) - 5, (len(models) + 1) // 2)
            for split, paths in (("pretrain", models[:cut]), ("target", models[cut:])):
                for model in paths:
                    if not Path(model).is_file():
                        missing.append(str(model))
                    choices[split].add(identity(model))
                    counts[split] += 1
        if not counts["target"]:
            empty.append(category)
    return choices, {"categorized_objects": len(native_objects.OBJ_CATEGORIES),
                     "pretrain_unique": len(choices["pretrain"]), "target_unique": len(choices["target"]),
                     "cross_partition_aliases": sorted(choices["pretrain"] & choices["target"]),
                     "categories_without_target_instances": empty, "missing_model_files": missing,
                     "registry_source_sha256": file_hash(native_objects.__file__)}


def sampled(plan, choices):
    check = []
    for group in plan["groups"]:
        config = TaskConfig.from_dict(group["config"])
        expected = "pretrain" if group["split"] == "training" else "target"
        if config.kwargs["obj_instance_split"] != expected:
            raise ValueError("Object audit requires separate training and evaluation instance pools")
        for seed in plan["suite"]["seeds"]:
            env = None
            try:
                env = make_environment(replace(config, cameras=()))
                env.reset(seed)
                seen = [identity(entry["info"]["mjcf_path"]) for entry in env.env.object_cfgs]
                row = {"expected": expected, "objects": seen,
                       "outside_partition": sorted(set(seen) - choices[expected]),
                       "overlap": sorted(set(seen) & choices["target" if expected == "pretrain" else "pretrain"])}
            except Exception as error:  # Rare categories can have no target instances.
                row = {"error": f"{type(error).__name__}: {error}"}
            check.append({"group": group["id"], "seed": seed, **row})
            print(json.dumps(check[-1]), flush=True)
            if env is not None:
                env.close()
    return check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    args = parser.parse_args()
    choices, report = catalog()
    if args.plan:
        report["sampled_native_cases"] = sampled(json.loads(args.plan.read_text()), choices)
    write_json(args.output, {"scope": "Imported logical asset IDs, not newly authored objects", **report})
    return 1 if any(row.get("error") or row["outside_partition"] or row["overlap"]
                    for row in report.get("sampled_native_cases", [])) else 0


if __name__ == "__main__":
    raise SystemExit(main())
