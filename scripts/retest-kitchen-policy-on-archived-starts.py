"""Evaluate another frozen checkpoint on verified recorded starts without repeating archived arms."""

import argparse
import importlib.util
import json
from pathlib import Path

from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_audit import checkpoint_identity, observation_hash
from roboscenario.kitchen_tasks import register_tasks


def load_trial():
    spec = importlib.util.spec_from_file_location("archived_kitchen_policy_test",Path(__file__).with_name(
        "compare-kitchen-policies.py",
    ))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.trial


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paired",type=Path)
    p.add_argument("plan",type=Path)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--model-python",type=Path,required=True)
    p.add_argument("--model-entry",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    root = args.paired.resolve()
    protocol = json.loads((root/"protocol.json").read_text())
    prior = json.loads((root/"summary.json").read_text())
    plan = json.loads(args.plan.read_text())
    if digest(plan) != protocol["plan_sha256"] or prior["matched"] != prior["scheduled"]:
        raise ValueError("Only fully matched, locked archived comparison cases can be extended")
    groups = {(g["room"],g.get("sensor_profile","three-rgb")):g for g in plan["groups"]
              if g["split"]=="evaluation" and g["config"]["task"]==protocol["task"]}
    identity = checkpoint_identity(args.checkpoint)
    work = []
    for old in prior["episodes"]:
        group = groups[old["room"],old.get("sensor_profile","three-rgb")]
        if group["config"]["kwargs"]["layout_and_style_ids"][0][0] in identity["seen_layouts"]:
            raise ValueError("The frozen checkpoint already saw an evaluation layout")
        seed, reference = old["seed"], old["action"]
        directory = root/f"{group['id']}-seed-{seed}"
        archive = (directory/reference["archive"]).resolve()
        if (not archive.is_relative_to(directory) or file_hash(archive)!=reference["archive_sha256"]
                or reference["status"]!="completed"):
            raise ValueError("An archived reference was changed or not completed")
        source = Episode(archive)
        archived = source.spec.config.to_dict()
        expected = reference["receipt"]
        config = TaskConfig.from_dict(group["config"])
        if (source.manifest["seed"] != seed or digest(archived)!=expected["config_sha256"]
                or observation_hash(source.observation(0))!=expected["public_observation_sha256"]
                or source.summary()["success"] is not reference["success"]
                or any(value!=archived[k] for k,value in config.to_dict().items() if k!="instruction")):
            raise ValueError("An archived reference no longer matches its recorded native start")
        work.append((directory.name,config,seed,expected,reference["success"],old.get("retrained",{}).get("success")))
    args.output.mkdir(parents=True,exist_ok=False)
    register_tasks()
    run = load_trial()
    command = [str(args.model_python),str(args.model_entry),"serve","--replan","3","--checkpoint",str(args.checkpoint)]
    rows = []
    for case,config,seed,expected,control,treatment in work:
        directory = args.output/case
        directory.mkdir()
        evaluated = run(config,seed,directory,"extra_checkpoint",command,expected=expected,
                        match_fields=tuple(expected))
        row = {"case":case,"seed":seed,"action_archived":control,"candidate_archived":treatment,"frozen":evaluated}
        rows.append(row)
        write_json(directory/"case.json",row)
        print(case,control,treatment,evaluated.get("success"),flush=True)
    matched = [row for row in rows if row["frozen"]["status"]=="completed"]
    write_json(args.output/"summary.json",{"scope":"Replay of held-out starts, one new observation-only checkpoint",
                                          "original_comparison_sha256":file_hash(root/"summary.json"),
                                          "weights_sha256":identity["weights_sha256"],"scheduled":len(rows),
                                          "matched":len(matched),"frozen_successes":sum(row["frozen"]["success"] for row in matched),
                                          "episodes":rows})
    return int(len(matched)!=len(rows))


if __name__ == "__main__":
    main()
