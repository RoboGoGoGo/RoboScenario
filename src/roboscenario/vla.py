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
PATH_FORMAT = "roboscenario.panda-paths/1"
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
    if "sampling" in schedule:
        return {
            **CONTRACT,
            "steps": "episode.steps",
            "teacher": vla_libero.TEACHER.get(
                task, "Scripted access to initial package geometry and target positions"
            ),
        }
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
        or not 1 <= sum(sizes.values()) <= count
    ):
        raise ValueError("Incomplete VLA schedule")
    if "sampling" in schedule:
        from .panda_paths import _groups as path_groups

        yield from path_groups(schedule, count)
        return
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
    sampled = "sampling" in schedule
    starts, seen = set(), set()
    for entries in _groups(schedule, len(episodes)):
        group = set()
        for key, identity in entries.items():
            row = episodes.get(key, {})
            if (
                not isinstance(row, dict)
                or any(row.get(k) != v for k, v in identity.items())
                or row.get("control") is not identity["control"]
                or (
                    sampled
                    and (
                        type(row.get("steps")) is not int
                        or row["steps"] < (58 if schedule["task"] == "mug" else 6)
                    )
                )
                or (not sampled and "steps" in row)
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
    return _manifest(path)[0]


def _manifest(path):
    raw = local_file(path, "manifest.json").read_bytes()
    doc = json.loads(raw)
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("schedule"), dict)
        or doc.get("format") != (PATH_FORMAT if "sampling" in doc["schedule"] else FORMAT)
        or not isinstance(doc.get("episodes"), dict)
        or doc.get("contract") != _contract(doc["schedule"])
    ):
        raise ValueError("Unsupported VLA recording")
    _views(doc)
    _check_schedule(doc)
    if doc["format"] == PATH_FORMAT:
        from .panda_paths import _check_plan

        _check_plan(path, doc)
    return doc, sha256(raw).hexdigest()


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
        "frames_per_view": sum(r.get("steps", panda.STEPS) + 1 for r in rows),
        "training_episodes": train,
        "training_steps": sum(r.get("steps", panda.STEPS) for r in rows if _eligible(r)),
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
    steps = row.get("steps", panda.STEPS)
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


def _indices(doc, views):
    names = [d["mount"]["name"] for d in doc["cameras"]]
    selected = names if views is None else list(views)
    if not selected or len(set(selected)) != len(selected) or set(selected) - set(names):
        raise ValueError(f"Choose unique views from {names}")
    return {name: names.index(name) for name in selected}


def _spatial_path(tcp):
    """Interpolate the measured tool position at equal fractions of its travel."""
    points = np.asarray(tcp, dtype=np.float64)
    distances = np.linalg.norm(np.diff(points, axis=0), axis=1)
    arc = np.r_[0.0, distances.cumsum()]
    keep = np.r_[True, np.diff(arc) > 0]
    query = np.linspace(0.0, arc[-1], 101)
    return np.column_stack([np.interp(query, arc[keep], axis[keep]) for axis in points.T])


def path_diversity(path):
    """Compare successful training routes within each matched start and goal.

    Measure the peak XYZ separation from the first eligible route at equal
    fractions of distance traveled. A pause on the same curve adds no distance.
    Ignore holds and never read the trajectories of reserved or failed attempts.
    """
    doc, digest = _manifest(path)
    if doc["format"] != PATH_FORMAT:
        raise ValueError("Expected a dataset from PandaScene.save or generate_paths")
    gaps = []
    groups = motions = duplicates = 0
    repeated = set()
    for layout in _groups(doc["schedule"], len(doc["episodes"])):
        baselines = {}
        for key in layout:
            row = doc["episodes"][key]
            goal = row["goal"]
            if not _eligible(row) or goal in {"still", "hold"}:
                continue
            data = _trajectory(path, key, row, doc["size"], len(doc["cameras"]))
            commands = sha256(data["action"].tobytes()).hexdigest()
            if commands != row["sha256"]:
                raise ValueError(f"{key} path controls changed")
            curve = _spatial_path(data["tcp"])
            motions += 1
            if goal not in baselines:
                groups += 1
                baselines[goal] = (curve, {commands})
                continue
            first, seen = baselines[goal]
            repeated.add((row["case"], goal))
            duplicates += int(commands in seen)
            seen.add(commands)
            gaps.append(float(np.linalg.norm(curve - first, axis=1).max() * 1000))
    return {
        "manifest_sha256": digest,
        "training_movements": motions,
        "layout_goals": groups,
        "repeated_layout_goals": len(repeated),
        "duplicate_control_sequences": duplicates,
        "comparisons": len(gaps),
        "peak_separation_mm": (
            {"min": min(gaps), "median": float(np.median(gaps)), "max": max(gaps)} if gaps else None
        ),
    }


def _inputs(data, rgb, instruction, indices):
    """Return isolated arrays with the same types offline and during control."""
    return {
        "instruction": instruction,
        "rgb": {name: rgb[i].copy() for name, i in indices.items()},
        **{key: np.array(data[key], dtype=np.float32, copy=True) for key in PROPRIO},
    }


def _check_chunk(chunk_size):
    if type(chunk_size) is not int or not 1 <= chunk_size <= panda.STEPS:
        raise ValueError(f"Choose an action chunk size from 1 to {panda.STEPS}")


class TrainingSet:
    """Index unique, compatible training demonstrations across Panda recordings.

    Indexing reads one trajectory and returns its pre-action inputs and action
    sequence. No episode identity, outcomes, masks or future terminal image
    are supplied to a model. Use samples() for individual causal observations.
    """

    def __init__(self, paths, *, views=None):
        paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
        if not paths:
            raise ValueError("Choose at least one VLA dataset")
        selected = None if views is None else tuple(views)
        self._episodes = []
        self._steps = 0
        self._sources = []
        self.cameras = None
        layouts, starts, reserved = set(), set(), {}
        for path in map(Path, paths):
            path = path.resolve()
            doc, digest = _manifest(path)
            task = doc["schedule"].get("task", "transfer")
            rows = doc["episodes"]
            indices = _indices(doc, selected)
            cameras = [doc["cameras"][i] for i in indices.values()]
            if self.cameras is not None and self.cameras != cameras:
                raise ValueError(
                    "Match selected camera mounts, order and resolution across datasets"
                )
            self.cameras = cameras
            # Include held-out layouts in the overlap check. Re-rendering the
            # same case can change image hashes without changing the task.
            bench = "transfer" if task == "sort" else task
            cases = {(bench, row["case"]) for row in rows.values()}
            hashes = {row["start"] for row in rows.values()}
            if cases & layouts or hashes & starts:
                raise ValueError("Repeated layouts or physical starts across VLA datasets")
            layouts.update(cases)
            starts.update(hashes)
            goal = doc["schedule"]["reserved_goal"]
            if reserved.setdefault(bench, goal) != goal:
                raise ValueError("Conflicting reserved goals across VLA datasets")
            included = []
            for key, row in rows.items():
                if _eligible(row):
                    self._episodes.append((path, key, row, len(doc["cameras"]), indices))
                    self._steps += row.get("steps", panda.STEPS)
                    included.append(key)
            self._sources.append({"task": task, "manifest_sha256": digest, "episodes": included})

    def __len__(self):
        return len(self._episodes)

    def summary(self):
        """Return training membership for provenance, separate from model inputs."""
        return {
            "format": "roboscenario.panda-training/1",
            "sources": self._sources,
            "cameras": self.cameras,
            "control_hz": panda.CONTROL_HZ,
            "training_episodes": len(self),
            "training_steps": self._steps,
        }

    def _load(self, index):
        path, key, row, count, indices = self._episodes[index]
        data = _trajectory(path, key, row, self.cameras[0]["width"], count)
        return data, row["instruction"], indices

    def __getitem__(self, index):
        data, instruction, indices = self._load(index)
        state = {k: data[k][:-1] for k in PROPRIO}
        inputs = _inputs(state, data["rgb"][:-1].swapaxes(0, 1), instruction, indices)
        return {"inputs": inputs, "action": data["action"].astype(np.float32)}

    def samples(self, *, chunk_size=1):
        """Yield a single current observation and a masked chunk, never across resets."""
        _check_chunk(chunk_size)
        for i in range(len(self)):
            data, instruction, indices = self._load(i)
            steps = len(data["action"])
            for t in range(steps):
                state = {k: data[k][t] for k in PROPRIO}
                inputs = _inputs(state, data["rgb"][t], instruction, indices)
                n = min(chunk_size, steps - t)
                targets = np.zeros((chunk_size, 4), dtype=np.float32)
                targets[:n] = data["action"][t : t + n]
                yield {
                    "inputs": inputs,
                    "action": targets,
                    "action_mask": np.arange(chunk_size) < n,
                }


def training_samples(path, *, chunk_size=1, views=None):
    """Read one recording or several compatible recordings in the supplied order.

    Each step starts one chunk. Zero padding has a false mask and must be
    excluded from the loss. Never cross a reset or emit a terminal observation.
    """
    _check_chunk(chunk_size)
    yield from TrainingSet(path, views=views).samples(chunk_size=chunk_size)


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
        row.get("steps", panda.STEPS) + 1,
        len(doc["cameras"]),
        doc["size"],
        doc["size"],
    ):
        raise ValueError(f"{key} invalid instance stream")
    if fingers is None:
        fingers = _finger_labels()
    task = doc["schedule"].get("task", "transfer")
    if task in ("transfer", "sort"):

        def package_masks(frames, goal):
            package = 11 if goal.startswith("green-") else 10
            destination = {"blue": 2, "orange": 3}.get(goal.split("-")[-1])
            return _visible(frames, package, destination, fingers, minimum)

        first, *later = row["goal"].split("-then-")
        if not later:
            return package_masks(ids[:-1], first)
        cut = row["measurements"]["handoff_tick"]
        left = package_masks(ids[:cut], first)
        right = package_masks(ids[cut:-1], later[0])
        return {key: np.concatenate((values, right[key])) for key, values in left.items()}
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
        total += row.get("steps", panda.STEPS)

    def column(index):
        return {tag: int(count[index]) for tag, count in counts.items()}

    return {
        "min_pixels": min_pixels,
        f"training_{task}_steps": total,
        "views": {name: column(i) for i, name in enumerate(names)},
        "union": column(-1),
    }
