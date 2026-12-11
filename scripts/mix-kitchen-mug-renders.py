"""Mix supported mug poses at a fixed training count and frozen holdout."""

import argparse
import json
from pathlib import Path

import numpy as np

from roboscenario.kitchen import digest, file_hash, write_json


def rows(path):
    plan = json.loads((path / "plan.json").read_text())
    summary = json.loads((path / "summary.json").read_text())
    if summary["plan_sha256"] != digest(plan):
        raise ValueError("Rendered source manifest no longer matches the plan")
    indexed = {}
    for row in summary["episodes"]:
        case = row["group"], row["seed"]
        file = (path / row["archive"]).resolve()
        if case in indexed or not file.is_relative_to(path.resolve()) or file_hash(file) != row["sha256"]:
            raise ValueError("Rendered case is duplicated or no longer matches its receipt")
        indexed[case] = row
    return plan, summary, indexed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("canonical", type=Path)
    parser.add_argument("shifted", type=Path)
    parser.add_argument("--validation-layout", type=int, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan, standard, canonical = rows(args.canonical)
    current, shifted, augmented = rows(args.shifted)
    if (plan != current or canonical.keys() != augmented.keys() or standard["size"] != shifted["size"]
            or standard["target_task"] != shifted["target_task"] or not shifted["mug_placement_variation"]):
        raise ValueError("Mixture needs identically scheduled fixed and pose-varied visual packets")
    validation = set(args.validation_layout)
    groups = {g["id"]:g for g in plan["groups"]}
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    receipts = []
    for case, old in canonical.items():
        alt = augmented[case]
        case_path = output / old["archive"]
        [(layout, _)] = groups[case[0]]["config"]["kwargs"]["layout_and_style_ids"]
        path = args.canonical / old["archive"]
        if old["split"] == "evaluation" or layout in validation:
            case_path.hardlink_to(path)
            receipts.append({**old, "changed_placement_frames": 0})
            continue
        with np.load(path, allow_pickle=False) as raw_a, np.load(args.shifted / alt["archive"], allow_pickle=False) as raw_b:
            standard_size = old["frames"]
            if alt["frames"] != standard_size or not np.array_equal(raw_a["camera_index"], raw_b["camera_index"]):
                raise ValueError("Training camera pairing or frame denominator changed")
            mix = ((np.arange(standard_size)//2) % 2 == case[1] % 2) & raw_b["placement_changed"]
            packet = {key: raw_a[key].copy() for key in raw_a.files}
            for key in packet.keys() - {"target_xyz_base_m"}:
                packet[key][mix] = raw_b[key][mix]
            true = np.repeat(np.asarray(packet["target_xyz_base_m"])[None], standard_size, axis=0)
            true[mix] = raw_b["frame_target_xyz_base_m"][mix]
            packet.update(frame_target_xyz_base_m=true, placement_changed=mix)
        with case_path.open("xb") as stream:
            np.savez_compressed(stream, **packet)
        receipts.append({**old, "sha256": file_hash(case_path), "changed_placement_frames": int(mix.sum()),
                         "direct_projection_count": int(packet["ray_visible"].sum()),
                         "fixture_visible_count": int(packet["fixture_mask"].any(axis=(1,2)).sum()),
                         "source_sha256s": [old["sha256"],alt["sha256"]]})
    write_json(output / "plan.json", plan)
    write_json(output / "summary.json", {**standard, "mug_placement_variation": True,
                                         "validation_layouts_unchanged": sorted(validation),
                                         "mixture_sha256": file_hash(__file__), "episodes": receipts})


if __name__ == "__main__":
    main()
