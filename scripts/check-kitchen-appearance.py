"""Compare original material palettes with matched native geometry and resets."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_tasks import register_tasks

PHYSICS_FIELDS = ("geom_type", "geom_size", "geom_pos", "geom_quat", "geom_bodyid", "geom_contype", "geom_conaffinity",
                  "geom_friction", "geom_solref", "geom_solimp", "body_mass", "body_inertia", "jnt_range", "qpos0")


def capture(group, seed):
    adapter = make_environment(TaskConfig.from_dict(group["config"]))
    try:
        obs = adapter.reset(seed)
        sim = adapter.env.sim
        physics = {field: getattr(sim.model, field).copy() for field in PHYSICS_FIELDS}
        qpos, qvel = sim.data.qpos.copy(), sim.data.qvel.copy()
        roles = {}
        for role in ("floor", "wall", "worktop", "cabinet"):
            name = f"rs_surface_{role}"
            try:
                index = sim.model._model.material(name).id
            except KeyError:
                continue
            roles[role] = int(np.count_nonzero(sim.model.geom_matid == index))
        for _ in range(3):
            zero = np.zeros(len(adapter.spec.action_names))
            result = adapter.step(zero)
            if result.terminated or result.truncated:
                raise ValueError("Appearance validation needs an unfinished native reset")
        return {"metadata": adapter.spec.task_metadata, "images": obs.images, "state": obs.state,
                "physics": physics, "qpos": qpos, "qvel": qvel, "after_qpos": sim.data.qpos.copy(),
                "after_qvel": sim.data.qvel.copy(), "roles": roles}
    finally:
        adapter.close()


def compare(left, right, seed):
    no_style = deepcopy(right["config"])
    blueprint = no_style["kwargs"]["room_blueprint"]
    style = blueprint.pop("appearance")
    identity = blueprint.pop("appearance_sha256")
    if digest(style) != identity or left["config"] != no_style:
        raise ValueError("The proposed visual test changes more than the declared material palette")
    control, candidate = capture(left, seed), capture(right, seed)
    for field in PHYSICS_FIELDS:
        if not np.array_equal(control["physics"][field], candidate["physics"][field]):
            raise ValueError(f"Appearance changed native physics data: {field}")
    for field in ("qpos", "qvel", "state", "after_qpos", "after_qvel"):
        if not np.array_equal(control[field], candidate[field]):
            raise ValueError(f"Appearance changed physical reset or controls: {field}")
    if (candidate["metadata"].get("room_appearance_sha256") != identity or len(candidate["roles"]) != 4
            or any(count <= 0 for count in candidate["roles"].values()) or control["roles"]):
        raise ValueError("Native material bindings disagree with the palette declaration")
    pixels = {cam: float(np.any(control["images"][cam] != candidate["images"][cam], axis=2).mean())
              for cam in control["images"]}
    if max(pixels.values()) <= .05:
        raise ValueError("The physically matched renders did not show the original palette")
    receipt = {"group": left["id"], "seed": seed, "matched_physical_start": True, "matched_controls": 3,
               "appearance_sha256": identity, "bound_visual_geoms": candidate["roles"],
               "changed_rgb_pixel_fraction": pixels}
    camera = max(pixels, key=pixels.get)
    return receipt, (control["images"][camera], candidate["images"][camera])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--room", action="append")
    args = parser.parse_args()
    left, right = (json.loads(path.read_text()) for path in (args.control, args.candidate))
    baseline, candidate = ({g["id"]:g for g in plan["groups"] if g["config"]["task"] == args.task
                            and (not args.room or g["room"] in args.room)}
                           for plan in (left, right))
    if not baseline or baseline.keys() != candidate.keys() or left["suite"]["seeds"] != right["suite"]["seeds"]:
        raise ValueError("Both plans need the same task cases and seeds")
    register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    receipts, comparisons = [], []
    for group in baseline:
        for seed in left["suite"]["seeds"]:
            result, pair = compare(baseline[group], candidate[group], seed)
            receipts.append(result)
            comparisons.append(pair)
            print(json.dumps(result), flush=True)
    sheet = Image.new("RGB", (768, 23+len(comparisons)*384), (30, 33, 36))
    title = ImageDraw.Draw(sheet)
    title.text((9, 6), "Native donor materials", fill=(230, 232, 235))
    title.text((393, 6), "Original RoboScenario palette", fill=(230, 232, 235))
    for index, pair in enumerate(comparisons):
        for side, rgb in enumerate(pair):
            sheet.paste(Image.fromarray(rgb).resize((384,384), Image.Resampling.BICUBIC), (side*384,23+384*index))
    sheet.save(args.output/"native-materials.png")
    write_json(args.output/"summary.json", {"scope": "Matched native scene physics and material changes",
                                           "matched": len(receipts), "cases": receipts})


if __name__ == "__main__":
    main()
