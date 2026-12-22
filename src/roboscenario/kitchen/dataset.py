"""Portable learner inputs and future effort chunks from a completed kitchen batch."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ..room_rgbd_capture import local_file, sha256
from .batch import _check_groups, _read, name, validate_plan
from .cameras import covered
from .station import TASKS
from .trials import FORMAT

CHANNELS = ("front_rgb", "wrist_rgb", "q", "v")


def episode(folder, row):
    """Recheck the indexed trace and each pre-action input including the terminal state."""
    source = folder / "source"
    sensors = folder / "sensors"
    header = local_file(source, "manifest.json")
    trace = local_file(source, "trace.npz")
    info = _read(header)
    capture = _read(local_file(sensors, "manifest.json"))
    (trial,) = capture["trials"]
    text = TASKS[row["task"]]
    if (
        row["controller"] != "teacher"
        or not row["outcome"]["passed"]
        or info.get("ingredients") != row.get("ingredients")
        or info["format"] != FORMAT
        or info["sha256"] != row["sha256"]
        or sha256(trace) != row["sha256"]
        or any(
            info[key] != row[key]
            for key in ("seed", "room", "task", "item", "controller", "outcome")
        )
        or capture["source_sha256"] != sha256(header)
        or trial["start_group"] != row["group"]
        or info["instruction"] != text
        or trial["instruction"] != text
        or trial["outcome"] != row["outcome"]
        or trial["robot"] != info["robot"]
        or not covered(trial, row["item"], info.get("items", []))
        or ("reset" in row and trial["frames"][0]["observation_sha256"] != row["reset"])
        or trial["control_hz"] != 250
        or trial["joints"] != info["joints"]
        or trial["action"] != "joint_effort"
        or len(trial["frames"]) != row["pairs"] + 1
        or info["steps"] != 25 * row["pairs"]
    ):
        raise ValueError("Kitchen source, observations or eligibility changed")
    arrays = {key: [] for key in CHANNELS}
    with np.load(trace, allow_pickle=False) as raw:
        action = raw["effort"]
        q, v = raw["q"], raw["v"]
        times = raw["time_s"][::25]
    width = len(info["joints"])
    if (
        action.shape != (info["steps"], width)
        or q.shape != (info["steps"] + 1, width)
        or v.shape != q.shape
        or not np.array_equal(times, np.arange(len(times)) * 25 * 0.004)
    ):
        raise ValueError("Wrong joint width, length or clock")
    for i, frame in enumerate(trial["frames"]):
        tick = i * 25
        path = local_file(sensors, "observations/" + frame["file"])
        if (
            frame["tick"] != tick
            or frame["time_s"] != tick / 250
            or sha256(path) != frame["observation_sha256"]
        ):
            raise ValueError("Changed kitchen frame or timestamp")
        with np.load(path, allow_pickle=False) as obs:
            if (
                not np.array_equal(obs["previous_action"], action[max(tick - 25, 0) : tick])
                or not np.array_equal(obs["q"], q[tick])
                or not np.array_equal(obs["v"], v[tick])
            ):
                raise ValueError("Observation and raw trajectory disagree")
            for key in ("front_rgb", "wrist_rgb"):
                if obs[key].dtype != np.uint8 or obs[key].shape != (160, 224, 3):
                    raise ValueError("Unexpected kitchen RGB image")
            for key in CHANNELS:
                arrays[key].append(obs[key])
    return dict(
        instruction=np.array(text),
        time_s=times,
        action=action.reshape(-1, 25, width),
        **{k: np.stack(v) for k, v in arrays.items()},
    )


def eligible(root, *, include_holds=True):
    spec = _read(local_file(root, "plan.json"))
    validate_plan(spec)
    report = _read(local_file(root, "index.json"))
    rows = report["attempts"]
    if report["errors"] or len(rows) != len(spec["attempts"]):
        raise ValueError("Incomplete kitchen batch")
    for row, expected in zip(rows, spec["attempts"], strict=True):
        if "error" in row or any(row[key] != v for key, v in expected.items()):
            raise ValueError("Kitchen index disagrees with split plan")
    _check_groups(rows)
    for row in rows:
        if row["task"] in ("hold", "cups_hold") and not include_holds:
            continue
        if row["controller"] == "teacher" and row["outcome"]["passed"]:
            yield row


def export(root, output, *, include_holds=False):
    root, output = Path(root), Path(output)
    if output.exists():
        raise FileExistsError(f"Choose a fresh export directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "dataset"
        rows = []
        binding = None
        for row in eligible(root, include_holds=include_holds):
            folder = root / name(row)
            data = episode(folder, row)
            info = _read(folder / "source/manifest.json")
            current = {k: info[k] for k in ("robot", "joints", "effort_units")}
            if binding is not None and current != binding:
                raise ValueError("Incompatible kitchen joint order")
            binding = current
            path = dest / row["split"] / f"{len(rows):06}.npz"
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(path, **data)
            with np.load(path, allow_pickle=False) as saved:
                if any(not np.array_equal(saved[k], v) for k, v in data.items()):
                    raise ValueError("Kitchen export round trip failed")
            rows.append(
                dict(
                    file=path.relative_to(dest).as_posix(),
                    sha256=sha256(path),
                    source_sha256=row["sha256"],
                    room=row["room"],
                    task=row["task"],
                    item=row["item"],
                    landmark=info.get("landmark"),
                    **(dict(stock=info["stock"]) if "stock" in info else {}),
                    **(dict(refrigerator=info["refrigerator"]) if "refrigerator" in info else {}),
                    **(
                        dict(placements=info["outcome"]["placements"])
                        if "placements" in info["outcome"]
                        else {}
                    ),
                    **(dict(ingredients=row["ingredients"]) if "ingredients" in row else {}),
                    seed=row["seed"],
                    split=row["split"],
                    start=row["start"],
                    reserved=row["reserved"],
                    pairs=row["pairs"],
                )
            )
        if not rows:
            raise ValueError("No verified kitchen demonstrations")
        manifest = dict(
            format="roboscenario.kitchen-pairs/2",
            **binding,
            observation_hz=10,
            control_hz=250,
            episodes=rows,
        )
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        dest.rename(output)
    return dict(episodes=len(rows), pairs=sum(r["pairs"] for r in rows))
