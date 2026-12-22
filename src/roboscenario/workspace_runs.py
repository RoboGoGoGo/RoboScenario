"""Durable scene runs. The API accepts catalog choices and server-generated IDs only."""

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

import numpy as np

from .room_rgbd_capture import sha256
from .scene_trials import FORMAT, kitchen_seed, manipulation_control, recording, replay_motion
from .sensor_capture import capture
from .sensor_demo import render
from .workspace import _instance


def _write(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, allow_nan=False, separators=(",", ":"))


def _file(root, name, digest=None):
    path = root / name
    if path.resolve() != path or not path.is_file() or (digest and sha256(path) != digest):
        raise ValueError("Missing or changed recording file")
    return path


def _read(root, name, digest=None):
    return json.loads(_file(root, name, digest).read_bytes())


def _path(workspace, uid):
    root = Path(workspace).resolve() / "episodes"
    if root.is_symlink() or not re.fullmatch("[0-9a-f]{32}", uid) or (root / uid).is_symlink():
        raise ValueError("Invalid trial ID")
    return root / uid


def _eligible(summary):
    control = manipulation_control(summary["scene"], summary["task"])
    return bool(
        control
        and control == summary["control"]
        and summary["passed"]
        and summary.get("covered", True)
        and any(k.endswith("_rgb") for k in summary["channels"])
    )


def _summary(root):
    summary = _read(root, "summary.json")
    if summary["id"] != root.name:
        raise ValueError("Trial ID mismatch")
    # Reclassify old files on read without altering archived recordings.
    summary["vla"] = _eligible(summary)
    return summary


def history(workspace):
    folder = Path(workspace).resolve() / "episodes"
    result = []
    if folder.is_dir() and not folder.is_symlink():
        for child in folder.iterdir():
            try:
                result.append(_summary(_path(workspace, child.name)))
            except (ValueError, KeyError, TypeError, OSError):
                continue
    return sorted(result, key=lambda t: t["created"], reverse=True)


def run(workspace, scene, task, control, record):
    if not isinstance(record, dict) or record.keys() - {
        "seed",
        "ingredients",
        "mount",
        "target",
        "rate",
        "width",
        "room",
        "sensors",
        "demo",
    }:
        raise ValueError("Unknown capture options")
    if not isinstance(scene, str) or not isinstance(task, str):
        raise ValueError("Choose a catalog task")
    rate = record.get("rate", 10)
    width = record.get("width", 160)
    room = record.get("room", False)
    demo = record.get("demo", False)
    if (
        type(width) is not int
        or width not in (160, 320)
        or type(rate) is not int
        or rate not in (5, 10, 20)
        or type(room) is not bool
        or type(demo) is not bool
    ):
        raise ValueError("Invalid sensor configuration")
    spec = dict(scene=scene, task=task, control=control)
    kitchen = manipulation_control(scene, task) == "teacher"
    if kitchen:
        from .kitchen.station import default_ingredients

        if record.keys() - {"seed", "demo", "ingredients"}:
            raise ValueError("Kitchen trials use fixed front and wrist cameras")
        ingredients = record.get("ingredients", default_ingredients(task))
        if ingredients is not None:
            spec["ingredients"] = (
                list(ingredients) if isinstance(ingredients, tuple) else ingredients
            )
        spec["seed"] = record.get("seed", kitchen_seed(task))
        if spec["seed"] is None:
            raise ValueError("Expected a kitchen seed")
    elif "seed" in record or "ingredients" in record:
        raise ValueError("Only kitchen trials accept a seed")
    elif task == "inspection":
        spec.update(mount=record.get("mount", "left"), target=record.get("target"))
    elif control == "follow":
        spec.update(mount=record.get("mount", "front"))
    episode = recording(spec)
    s, row, actions, outcome = episode
    diagnostic = s.action == "fixture_effort"
    installed = [] if diagnostic else [m.name for m in s.base.asset.sensors]
    extra = None
    size = (width, width * 5 // 8)
    if kitchen:
        from .kitchen.cameras import mounts

        extra = mounts(
            s.base,
            s.base.center,
            mobile=s.bench.mobile,
            storage=s.bench.storage,
            refrigerated=s.bench.fridge,
            refrigerator=s.bench.cold.asset.name if s.bench.fridge else None,
        )
        installed = [m["name"] for m in extra]
        size = (224, 160)
    selected = record.get("sensors", installed)
    if (
        not isinstance(selected, list)
        or not all(isinstance(k, str) for k in selected)
        or len(set(selected)) != len(selected)
        or set(selected) - set(installed)
    ):
        raise ValueError("Choose installed sensors")
    room = room or diagnostic or not selected
    uid = uuid4().hex
    destination = _path(workspace, uid)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".trial-") as tmp:
        raw = Path(tmp) / "source"
        raw.mkdir()
        _write(raw / "manifest.json", dict(format=FORMAT, spec=spec, id=uid))
        root = Path(tmp) / "run"
        capture(
            raw,
            root,
            rate=rate,
            select=selected,
            room_camera=room,
            policy_size=size,
            extra=extra,
            save_overview=True,
            _episode=episode,
        )
        raw.rename(root / "source")
        doc = _read(root, "manifest.json")
        trial = doc["trials"][0]
        frames = trial["frames"]
        with np.load(root / "observations" / frames[0]["file"], allow_pickle=False) as obs:
            channels = [k for k in obs.files if k != "previous_action"]
        cameras = [k[:-4] for k in channels if k.endswith("_rgb")]
        summary = dict(
            id=uid,
            created=datetime.now(timezone.utc).isoformat(),
            **spec,
            robot=None if diagnostic else trial["robot"],
            instruction=row["instruction"],
            passed=outcome["passed"],
            method=outcome.get("method", s.action),
            channels=channels,
            steps=len(actions),
            hz=s.hz,
            capture_sha256=sha256(root / "manifest.json"),
        )
        if kitchen and s.bench.paired:
            from .kitchen.cameras import covered

            summary.update(
                item=s.bench.item,
                landmark=s.bench.landmark,
                covered=covered(trial, s.bench.item, s.bench.items),
            )
        summary["vla"] = _eligible(summary)
        data = dict(
            outcome=outcome,
            dt_s=1 / s.hz,
            stride=1,
            motion=replay_motion(s, len(actions)),
            instances=[_instance(p, s.rig if p.name == s.base.name else None) for p in s.places],
            settings=dict(record, room=room, sensors=selected, rate=rate, width=size[0]),
            frames=[f["tick"] for f in frames],
            action=s.action,
            commands=actions.tolist(),
            labels={v: k for k, v in trial.get("instances", {}).items()},
            joints=trial.get("joints", []),
            visibility=[{k: f["sensors"][k]["visible_pixels"] for k in cameras} for f in frames],
        )
        _write(root / "replay.json", data)
        summary["replay_sha256"] = sha256(root / "replay.json")
        _write(root / "summary.json", summary)
        if demo:
            render(root)
        root.rename(destination)
    return uid


def read(workspace, uid, sensors):
    root = _path(workspace, uid)
    summary = _summary(root)
    data = _read(root, "replay.json", summary["replay_sha256"])
    _file(root, "manifest.json", summary["capture_sha256"])
    item = sensors.register(root)
    return {**summary, **data, "sensors": item}


def studio(workspace, uid, sensors):
    root = _path(workspace, uid)
    _file(root, "manifest.json", _summary(root)["capture_sha256"])
    render(root)
    return read(workspace, uid, sensors)


def export(workspace, uid, kind):
    """Export verification files or consecutive observation and next-command pairs."""
    root = _path(workspace, uid)
    summary = _summary(root)
    doc = _read(root, "manifest.json", summary["capture_sha256"])
    trial = doc["trials"][0]
    frames = trial["frames"]
    if kind not in ("vla", "capture") or (kind == "vla" and not summary["vla"]):
        raise ValueError("A VLA export requires a passing manipulation trial with RGB")
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        if kind == "capture":
            for name, digest in [
                ("source/manifest.json", doc["source_sha256"]),
                ("manifest.json", summary["capture_sha256"]),
                ("trajectory/000.npz", trial["trajectory_sha256"]),
                ("replay.json", summary["replay_sha256"]),
            ]:
                archive.write(_file(root, name, digest), name)
        pairs = []
        for i, f in enumerate(frames):
            name = f"000/{f['tick']:06}.npz"
            if f["file"] != name:
                raise ValueError("Invalid observation index")
            obs = _file(root, "observations/" + name, f["observation_sha256"])
            if kind == "capture":
                archive.write(obs, "observations/" + name)
                archive.write(
                    _file(root, "evaluation/" + name, f["evaluation_sha256"]), "evaluation/" + name
                )
                continue
            with np.load(obs, allow_pickle=False) as sample:
                if i > 0:
                    before = frames[i - 1]
                    actions = sample["previous_action"]
                    if len(actions) != f["tick"] - before["tick"]:
                        raise ValueError("Action length differs from tick interval")
                    with archive.open(f"actions/{i - 1:06}.npy", "w") as stream:
                        np.save(stream, actions, allow_pickle=False)
                    pairs.append(
                        dict(
                            observation=f"observations/{i - 1:06}.npz",
                            action=f"actions/{i - 1:06}.npy",
                            tick=before["tick"],
                            end_tick=f["tick"],
                        )
                    )
                if i + 1 < len(frames):
                    buf = io.BytesIO()
                    np.savez_compressed(
                        buf, **{k: sample[k] for k in summary["channels"] if k != "previous_action"}
                    )
                    archive.writestr(f"observations/{i:06}.npz", buf.getvalue())
        if kind == "vla":
            meta = dict(
                format="roboscenario.vla-pairs/1",
                trial=uid,
                **{
                    k: summary[k]
                    for k in ("scene", "task", "item", "landmark", "seed")
                    if k in summary
                },
                source_sha256=summary["capture_sha256"],
                instruction=trial["instruction"],
                robot=trial["robot"],
                action=trial["action"],
                joints=trial.get("joints", []),
                control_hz=trial["control_hz"],
                passed=trial["outcome"]["passed"],
                start_group=trial["start_group"],
                pairs=pairs,
            )
            archive.writestr("manifest.json", json.dumps(meta, allow_nan=False))
    return output.getvalue()
