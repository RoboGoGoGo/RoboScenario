"""Compare a calibrated RGB pick primitive to fixed picks on new, balanced layouts."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from roboscenario.kitchen.batch import name
from roboscenario.kitchen.dataset import eligible, episode
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import COLORS, Station
from roboscenario.kitchen.trials import execute
from roboscenario.sensor_capture import Rig
from roboscenario.sensor_sources import KitchenArm


def locate(rgb, cal, color):
    red, green, blue = rgb.astype(float).transpose(2, 0, 1)
    masks = {
        "red": (red > 1.9 * green) & (red > 2 * blue) & (red > 80) & (green < 1.6 * blue),
        "green": (green > 1.7 * red) & (green > 1.2 * blue) & (green > 60),
        "blue": (blue > 1.3 * green) & (green > 1.7 * red) & (blue > 80),
    }

    def project(mask, z):
        y, x = np.where(mask)
        if len(x) <= 10:
            raise ValueError("Insufficient color evidence for this fixed-palette baseline")
        pose = np.asarray(cal["camera_to_world_cv"])
        ray = pose[:3, :3] @ np.linalg.solve(cal["K"], [np.mean(x), np.mean(y), 1])
        return (pose[:3, 3] + ray * ((z - pose[2, 3]) / ray[2]))[:2]

    # Intersect rays with nominal color-centroid planes in this tabletop setup.
    return np.stack([project(masks[color], 0.787), project(masks["blue"], 0.78)])


def fit(root):
    train = []
    config = None
    for row in eligible(root):
        if row["split"] != "train" or row["task"] != "pack":
            continue
        folder = root / name(row)
        data = episode(folder, row)
        sensors = json.loads((folder / "sensors/manifest.json").read_bytes())
        config = sensors["config"]
        cal = sensors["trials"][0]["frames"][0]["sensors"]["front"]["calibration"]
        s = Station(row["seed"], "pack", row["item"])
        points = []
        # The teacher finishes descending to pick and release at these observed ticks.
        for tick in (350, 975):
            q = np.clip(data["q"][tick // 25], *s.model.limits.T)
            sites = s.arm.points(dict(zip(s.model.joint_names, q, strict=True)))
            points.append((sites["left_contact"][:2] + sites["right_contact"][:2]) / 2)
        color = row["item"]
        train.append((color, locate(data["front_rgb"][0], cal, color), np.stack(points)))
    if {c for c, _, _ in train} != set(COLORS):
        raise ValueError("Need both carton colors in training")
    return dict(
        residual=np.mean([xy - p for _, p, xy in train], 0).tolist(),
        fixed={c: np.mean([xy for k, p, xy in train if k == c], 0).tolist() for c in COLORS},
    ), config


def initial(seed, config):
    s = Station(seed, "pack")
    state = s.world.observe()
    arrays = {k: np.array([state["arm." + k]]) for k in ("q", "v")}
    for k in ("position", "rotation"):
        arrays[k] = np.array([[state[s.world.key(c + ".body", k)] for c in COLORS]])
    arrays["fixture"] = np.array([state[s.joint_key]])
    rig = Rig(KitchenArm(s, arrays), config)
    obs, _, meta = rig.sample(0)
    return obs["front_rgb"], meta["front"]["calibration"]


def test_case(job):
    out, seed, item, mode = job
    model = json.loads((out / "fit.json").read_bytes())
    station = Station(seed, "pack", item)
    color = station.other if mode == "swapped" else item
    if mode == "fixed":
        xy = np.array(model["fixed"][color])
    else:
        with np.load(out / f"{seed}.npz", allow_pickle=False) as image:
            xy = locate(image["rgb"], json.loads(image["cal"].item()), color) + model["residual"]
    # Replace the complete teacher program. Only the measured joint feedback is reused.
    station.moves = []
    station.transfer((*xy[0], 0.0), (*xy[1], 0.006))
    data = execute(station)
    result = score(station, data)
    path = out / f"{seed}-{item}-{mode}.npz"
    np.savez_compressed(path, **data)
    with np.load(path, allow_pickle=False) as trace:
        again = execute(Station(seed, "pack", item), efforts=trace["effort"])
        for k in again:
            np.testing.assert_array_equal(trace[k], again[k])
    return dict(seed=seed, item=item, mode=mode, predicted=xy.tolist(), **result)


def run(root, out, first_seed, per_side, workers):
    if min(per_side, workers) < 1:
        raise ValueError("Expected positive layout and worker counts")
    prior = {row["seed"] for row in json.loads((root / "plan.json").read_bytes())["attempts"]}
    model, config = fit(root)
    groups = {"red_left": [], "red_right": []}
    for seed in range(first_seed, first_seed + 100 * per_side):
        if seed in prior:
            continue
        s = Station(seed, "pack")
        group = groups["red_left" if s.pick["red"][0] < s.pick["green"][0] else "red_right"]
        if len(group) < per_side:
            group.append(seed)
        if all(len(g) == per_side for g in groups.values()):
            break
    else:
        raise ValueError("Could not find balanced fresh starts")
    out.mkdir(parents=True, exist_ok=False)
    (out / "fit.json").write_text(json.dumps(model, indent=2))
    (out / "plan.json").write_text(json.dumps(groups, indent=2))
    seeds = groups["red_left"] + groups["red_right"]
    for seed in seeds:
        rgb, cal = initial(seed, config)
        np.savez_compressed(out / f"{seed}.npz", rgb=rgb, cal=json.dumps(cal))
    modes = ("rgb", "fixed", "swapped")
    jobs = [(out, seed, c, m) for seed in seeds for c in COLORS for m in modes]
    # Render outside simulation workers. Avoid forking a running graphics backend.
    from multiprocessing import get_context

    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        rows = list(pool.map(test_case, jobs))
    (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    return {m: sum(r["passed"] for r in rows if r["mode"] == m) for m in modes}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--first-seed", type=int, required=True)
    p.add_argument("--per-side", type=int, default=3)
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    print(run(**vars(args)))
