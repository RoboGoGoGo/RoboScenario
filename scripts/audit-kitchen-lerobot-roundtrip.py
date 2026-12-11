"""Check a private learning dataset against its original native episode bytes."""

import argparse
import json
from pathlib import Path

import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from robogogogo.workbench.episodes import Episode
from robogogogo.workbench.lerobot_export import dataset_contract, transition_instruction

from roboscenario.kitchen import file_hash, write_json


def rgb(tensor):
    value = np.asarray(tensor)
    if value.ndim!=3 or value.shape[0]!=3:
        raise ValueError("Expected LeRobot CHW camera values")
    return np.rint(value.transpose(1,2,0)*255).astype(np.uint8)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("sources",nargs="+",type=Path)
    p.add_argument("--repo-id",required=True)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    directory = args.dataset.resolve()
    provenance = json.loads((directory/"robogogogo.json").read_text())
    selection = json.loads((directory/"kitchen-selection.json").read_text())
    selected = selection["kept"]
    reference = {p.name:p for root in args.sources for p in root.glob("*.zip")}
    source_hashes = [row["sha256"] for row in provenance["sources"]]
    if len(source_hashes)!=len(set(source_hashes)) or source_hashes!=[r["sha256"] for r in selected]:
        raise ValueError("LeRobot provenance changed the successful training selection")
    dataset = LeRobotDataset(args.repo_id,root=directory)
    rows,offset,quantization = [],0,0.
    for row,source in zip(selected,provenance["sources"],strict=True):
        path = reference[source["archive"]]
        archive = Episode(path)
        layout = int(archive.spec.task_metadata["layout_id"])
        if (file_hash(path)!=source["sha256"] or not archive.summary()["success"]
                or dataset_contract(archive.spec)!=provenance["dataset_contract"]
                or layout!=row["layout"] or layout in selection["layout_roles"]["evaluation"]):
            raise ValueError("An exported source is not a verified training success")
        ticks = sorted({0,archive.steps//2,archive.steps-1})
        for tick in ticks:
            frame = dataset[offset+tick]
            later = archive.images(tick+1)
            earlier = archive.images(tick)
            action = archive.data["action"][tick]
            quantization = max(quantization,float(np.max(np.abs(action-action.astype(np.float32)))))
            if (frame["task"]!=transition_instruction(archive,tick)
                    or not np.array_equal(np.asarray(frame["action"]),action.astype(np.float32))
                    or not np.array_equal(np.asarray(frame["observation.state"]),archive.data["state"][tick])
                    or not np.array_equal(np.asarray(frame["next.observation.state"]),archive.data["state"][tick+1])):
                raise ValueError(f"Public state/action alignment changed for {path.name} at {tick}")
            for sensor, name in provenance["camera_keys"].items():
                if (not np.array_equal(rgb(frame[f"observation.images.{name}"]),earlier[sensor])
                        or not np.array_equal(rgb(frame[f"next.images.{name}"]),later[sensor])):
                    raise ValueError(f"Native pixels changed for {path.name} at {tick}")
            final = tick==archive.steps-1
            if bool(np.asarray(frame["next.done"]).item())!=final:
                raise ValueError(f"Episode boundary changed for {path.name}")
        rows.append({"archive":path.name,"sha256":source["sha256"],"layout":layout,"steps":archive.steps,
                     "sampled_action_indices":ticks,"task":archive.spec.config.task})
        offset += archive.steps
    if len(dataset)!=offset:
        raise ValueError("LeRobot row count does not match the native action total")
    write_json(args.output,{"scope":"Private local roundtrip, sampled events and exact source hashes",
                            "episodes":len(rows),"transitions":offset,"sampled_transitions":sum(len(r["sampled_action_indices"]) for r in rows),
                            "max_sampled_float32_action_rounding":quantization,
                            "source_metadata_sha256":file_hash(directory/"robogogogo.json"),"rows":rows})


if __name__ == "__main__":
    main()
