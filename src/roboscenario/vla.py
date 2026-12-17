"""Read causal vision-language-action samples from verified Panda recordings."""

import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from re import fullmatch

import numpy as np

from . import panda_physics as panda
from . import vla_libero
from .camera_rig import View
from .room_rgbd_capture import local_file

FORMAT = "roboscenario.panda-vla/1"
PROPRIO = {"q": 9, "v": 9, "tcp": 3}
CONTRACT = {
    "robot": "Panda",
    "control_hz": panda.CONTROL_HZ,
    "steps": panda.STEPS,
    "joints": [f"joint{i}" for i in range(1, 8)] + ["finger_joint1", "finger_joint2"],
    "q_units": ["rad"] * 7 + ["m", "m"],
    "v_units": ["rad/s"] * 7 + ["m/s", "m/s"],
    "tcp": "world xyz in metres",
    "action": ["target_x_m", "target_y_m", "target_z_m", "closing_force_per_finger_N"],
    "controller": "Absolute world TCP setpoint and signed closing force. Positive closes.",
    "alignment": "Observation t precedes action t. Observation t+1 follows it.",
    "inputs": ["instruction", "rgb", "q", "v", "tcp"],
    "teacher": "Privileged initial payload geometry and target positions",
    "pixels": "RGB uint8, integer pixel centers, CV right/down/forward",
    "depth": "axial metres, background zero",
}


def _views(metadata):
    views = tuple(View(**d["mount"]) for d in metadata["cameras"])
    if not views or len({view.name for view in views}) != len(views):
        raise ValueError("Expected unique named views")
    expected = [view.description(metadata["size"]) for view in views]
    if json.loads(json.dumps(expected)) != metadata["cameras"]:
        raise ValueError("Inconsistent camera calibration")
    return views


def _contract(schedule):
    task = schedule.get("task", "transfer")
    if task == "transfer":
        return CONTRACT
    if task not in vla_libero.TEACHER:
        raise ValueError("Unknown Panda trial family")
    return {**CONTRACT, "teacher": vla_libero.TEACHER[task]}


def _groups(schedule, count):
    sizes = schedule["layouts"]
    if (
        set(sizes) != {"train", "development", "test"}
        or any(type(n) is not int or n < 0 for n in sizes.values())
        or sum(sizes.values()) > count
    ):
        raise ValueError("Incomplete VLA schedule")
    task = schedule.get("task", "transfer")
    if task != "transfer":
        for case in vla_libero.cases(schedule):
            yield vla_libero.attempts(task, case)
        return
    revision = schedule["revision"]
    goals = panda.CHOICES if revision == 3 else panda.GOALS
    reserved = schedule["reserved_goal"]
    if reserved is not None and (revision != 3 or reserved not in goals or reserved == "still"):
        raise ValueError("Invalid reserved goal")
    for case in panda.plan(schedule["seed"], revision=revision, **sizes):
        entries = {}
        for mode in (*goals, "weak"):
            goal = next(iter(goals)) if mode == "weak" else mode
            entries[case["id"] + "-" + mode] = {
                "case": case["id"],
                "layout_split": case["split"],
                "split": panda.episode_split(case, goal, reserved),
                "instruction": goals[goal],
                "goal": goal,
                "control": mode == "weak",
            }
        yield entries


def _check_schedule(doc):
    """Rebuild command identities and reserved combinations independently of outcomes."""
    schedule, episodes = doc["schedule"], doc["episodes"]
    transfer = schedule.get("task", "transfer") == "transfer"
    starts, seen = set(), set()
    for entries in _groups(schedule, len(episodes)):
        group = set()
        for key, identity in entries.items():
            row = episodes.get(key, {})
            if (
                not isinstance(row, dict)
                or any(row.get(k) != v for k, v in identity.items())
                or row.get("control") is not identity["control"]
                or row.get("status") not in {"success", "failure"}
                or (transfer and row["control"] and row["status"] != "failure")
                or row["measurements"]["success"] is not (row["status"] == "success")
            ):
                raise ValueError(f"{key} inconsistent VLA episode identity or result")
            for field in (
                "sha256",
                "start",
                "view_start",
                "trajectory_sha256",
                "evaluation_sha256",
            ):
                if not isinstance(row.get(field), str) or not fullmatch("[a-f0-9]{64}", row[field]):
                    raise ValueError(f"{key} invalid {field}")
            group.add((row["start"], row["view_start"]))
            seen.add(key)
        if len(group) != 1:
            raise ValueError("Expected matched physical and camera starts")
        start, _ = group.pop()
        if start in starts:
            raise ValueError("Expected distinct matched physical and camera starts")
        starts.add(start)
    if seen != episodes.keys():
        raise ValueError("Incomplete VLA schedule")


def manifest(path):
    """Inspect metadata and outcomes. Use training_samples() for policy inputs."""
    doc = json.loads(local_file(path, "manifest.json").read_bytes())
    if (
        not isinstance(doc, dict)
        or doc.get("format") != FORMAT
        or not isinstance(doc.get("schedule"), dict)
        or not isinstance(doc.get("episodes"), dict)
        or doc.get("contract") != _contract(doc["schedule"])
    ):
        raise ValueError("Unsupported VLA recording")
    _views(doc)
    _check_schedule(doc)
    return doc


def _eligible(row):
    return row["split"] == "train" and row["status"] == "success" and not row["control"]


def summary(doc):
    rows = list(doc["episodes"].values())
    train = sum(_eligible(row) for row in rows)
    return {
        "episodes": len(rows),
        "success": sum(row["status"] == "success" for row in rows),
        "failure": sum(row["status"] == "failure" for row in rows),
        "views": [d["mount"]["name"] for d in doc["cameras"]],
        "frames_per_view": (panda.STEPS + 1) * len(rows),
        "training_episodes": train,
        "training_steps": train * panda.STEPS,
    }


def _archive(path, folder, key, checksum):
    file = local_file(path, f"{folder}/{key}.npz")
    raw = file.read_bytes()
    if sha256(raw).hexdigest() != checksum:
        raise ValueError(f"{key} {folder} checksum mismatch")
    with np.load(BytesIO(raw), allow_pickle=False) as data:
        return dict(data)


def _trajectory(path, key, row, size, views):
    data = _archive(path, "trajectories", key, row["trajectory_sha256"])
    steps = panda.STEPS
    if (
        set(data) != {"rgb", "time", "action", *PROPRIO}
        or data["rgb"].shape != (steps + 1, views, size, size, 3)
        or data["rgb"].dtype != np.uint8
        or data["action"].shape != (steps, 4)
        or any(data[k].shape != (steps + 1, n) for k, n in PROPRIO.items())
        or data["time"].shape != (steps + 1,)
        or not np.allclose(
            data["time"], np.arange(steps + 1) / panda.CONTROL_HZ, rtol=0, atol=1e-10
        )
        or any(
            data[k].dtype.kind != "f" or not np.isfinite(data[k]).all()
            for k in ("time", "action", *PROPRIO)
        )
    ):
        raise ValueError(f"{key} invalid VLA trajectory")
    return data


def training_samples(path, *, chunk_size=1, views=None):
    """Yield only successful training commands with current inputs and masked action targets.

    Each step starts one chunk. Zero padding has a false mask and must be
    excluded from the loss. Never cross a reset or emit a terminal observation.
    """
    if type(chunk_size) is not int or not 1 <= chunk_size <= panda.STEPS:
        raise ValueError(f"Choose an action chunk size from 1 to {panda.STEPS}")
    path = Path(path)
    doc = manifest(path)
    names = [d["mount"]["name"] for d in doc["cameras"]]
    selected = names if views is None else list(views)
    if not selected or len(set(selected)) != len(selected) or set(selected) - set(names):
        raise ValueError(f"Choose unique views from {names}")
    indices = {name: names.index(name) for name in selected}
    for key, row in doc["episodes"].items():
        if not _eligible(row):
            continue
        data = _trajectory(path, key, row, doc["size"], len(names))
        for t in range(panda.STEPS):
            inputs = {k: data[k][t].astype(np.float32) for k in PROPRIO}
            inputs["instruction"] = row["instruction"]
            inputs["rgb"] = {name: data["rgb"][t, i].copy() for name, i in indices.items()}
            n = min(chunk_size, panda.STEPS - t)
            targets = np.zeros((chunk_size, 4), dtype=np.float32)
            targets[:n] = data["action"][t : t + n]
            yield {"inputs": inputs, "action": targets, "action_mask": np.arange(chunk_size) < n}


def _visible(ids, package, destination, fingers, minimum, *, name="package"):
    """Frame-by-view masks plus one column for coverage across all views."""

    def seen(label):
        visible = np.count_nonzero(ids == label, axis=(-1, -2)) >= minimum
        return np.column_stack((visible, visible.any(axis=1)))

    payload = seen(package)
    pads = seen(fingers[0]) & seen(fingers[1])
    counts = {
        name: payload,
        "both_fingers": pads,
        name + "_and_fingers": payload & pads,
    }
    if destination is not None:
        counts["destination"] = seen(destination)
        counts[name + "_and_destination"] = payload & counts["destination"]
    return counts


def _movement(row):
    return _eligible(row) and row["goal"] not in {"still", "hold"}


def _visibility(doc, key, ids, minimum, fingers=None):
    """Use only training movements and exclude the actionless terminal frame."""
    row = doc["episodes"][key]
    if not _movement(row):
        return None
    if ids.dtype != np.uint16 or ids.shape != (
        panda.STEPS + 1,
        len(doc["cameras"]),
        doc["size"],
        doc["size"],
    ):
        raise ValueError(f"{key} invalid instance stream")
    if fingers is None:
        fingers = _finger_labels()
    task = doc["schedule"].get("task", "transfer")
    if task == "transfer":
        package = 11 if row["goal"].startswith("green-") else 10
        destination = 2 if row["goal"].endswith("blue") else 3
        return _visible(ids[:-1], package, destination, fingers, minimum)
    label = 200 if task == "drawer" else 10
    return _visible(ids[:-1], label, None, fingers, minimum, name=task)


def _finger_labels():
    env = panda._robot(None, panda.PHYSICS_HZ[0] // panda.CONTROL_HZ)
    return [100 + i for i in env.fingers]


def coverage(path, *, min_pixels=8):
    """Count visible objects in pre-action frames of eligible training movements.

    Uses evaluator IDs only. A union can see the package in one camera and the
    destination in another. This is an occlusion diagnostic, not a policy score.
    """
    if type(min_pixels) is not int or min_pixels < 1:
        raise ValueError("Choose a positive pixel count")
    doc = manifest(path)
    task = doc["schedule"].get("task", "transfer")
    names = [d["mount"]["name"] for d in doc["cameras"]]
    fingers = _finger_labels()
    counts = {}
    total = 0
    for key, row in doc["episodes"].items():
        if not _movement(row):
            continue
        data = _archive(path, "evaluation", key, row["evaluation_sha256"])
        masks = _visibility(doc, key, data["instance"], min_pixels, fingers)
        for tag, visible in masks.items():
            counts[tag] = counts.get(tag, 0) + visible.sum(axis=0)
        total += panda.STEPS

    def column(index):
        return {tag: int(count[index]) for tag, count in counts.items()}

    return {
        "min_pixels": min_pixels,
        f"training_{task}_steps": total,
        "views": {name: column(i) for i, name in enumerate(names)},
        "union": column(-1),
    }
