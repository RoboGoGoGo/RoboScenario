"""Durable scene runs. The API accepts catalog choices and server-generated IDs only."""

import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

import numpy as np

from .kitchen import action_columns
from .kitchen.goals import step_metadata
from .room_rgbd_capture import sha256
from .runtime import pickup_runtime
from .scene_trials import FORMAT, manipulation_control, recording, replay_motion
from .sensor_capture import capture
from .tasks import task_steps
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
    if summary.get("robot") == "mobile_panda" and summary.get("method") == "joint_effort":
        # Before wheel drive was introduced, all kitchen runs used a parked
        # base. Keep their original files and capture hashes unchanged.
        summary.setdefault("action_mode", "arm_only")
        summary.setdefault("base_travel_m", 0.0)

    if "task_steps" not in summary and (steps := task_steps(summary["task"])):
        summary["task_steps"] = list(steps)
    if summary.get("task_steps"):
        summary["step_count"] = len(summary["task_steps"])
    summary["vla"] = _eligible(summary)
    return summary


def summary(workspace, uid):
    return _summary(_path(workspace, uid))


def thumbnail(workspace, uid):
    return _file(_path(workspace, uid), "kitchen.jpg").read_bytes()


def preview(workspace, uid):
    return _file(_path(workspace, uid), "demo/kitchen/preview.webp").read_bytes()


def _videos(root):
    """Only offer MP4s belonging to this exact four-view demo."""
    index = "demo/kitchen/video/index.json"
    if not (root / index).is_file():
        return {}
    doc = _read(root, index)
    _file(root, "demo/kitchen/manifest.json", doc["demo_sha256"])
    return doc["videos"]


def video(workspace, uid, view):
    root = _path(workspace, uid)
    if view not in ("room", "onboard", "front", "wrist"):
        raise ValueError("Unknown kitchen camera")
    digest = _videos(root)[view]
    return _file(root, f"demo/kitchen/video/{view}.mp4", digest).read_bytes()


def _history_row(root):
    try:
        return dict(
            _summary(root),
            has_demo=(root / "demo/kitchen/manifest.json").is_file(),
            has_preview=(root / "demo/kitchen/preview.webp").is_file(),
        )
    except (ValueError, KeyError, TypeError, OSError):
        return None


def history(workspace, *, cache=None):
    """List published episodes. A viewer can reuse summaries of complete, immutable runs."""
    folder = Path(workspace).resolve() / "episodes"
    if folder.is_symlink() or not folder.is_dir():
        if cache is not None:
            cache.clear()
        return []
    past = cache or {}
    ready, missing = {}, []
    with os.scandir(folder) as children:
        for child in children:
            if not re.fullmatch("[0-9a-f]{32}", child.name):
                continue
            try:
                if not child.is_dir(follow_symlinks=False):
                    continue
                key = (folder / child.name, child.inode())
            except OSError:
                continue  # removed between listing and stat
            if key in past:
                ready[key] = past[key]
            else:
                missing.append(key)
    paths = [key[0] for key in missing]
    if cache is not None and len(paths) >= 32:
        # The first visit can otherwise serialize thousands of cold disk reads.
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(_history_row, paths))
    else:
        rows = list(map(_history_row, paths))
    ready.update(zip(missing, rows, strict=True))
    if cache is not None:
        # A trainer can finish recording before its HD views are ready. Recheck
        # those IDs on every publication, including ensure_kitchen_demo().
        cache.clear()
        cache.update(
            (k, row) for k, row in ready.items() if row and row["has_demo"] and row["has_preview"]
        )
    return sorted((r for r in ready.values() if r), key=lambda r: r["created"], reverse=True)


def repeat_trial(workspace, uid, *, demo=True):
    """Rerun the teacher on the current kitchen using the exact saved request."""
    from . import recordings, tasks
    from .kitchen.ingredients import overrides

    root = _path(workspace, uid)
    row = _summary(root)
    if not row["vla"] or row["robot"] != "mobile_panda" or row["method"] != "joint_effort":
        raise ValueError("Expected a VLA-ready Mobile Panda recording")
    trial = recordings._checked_trial(root, row)
    if trial["outcome"]["passed"] is not True:
        raise ValueError("The recorded task did not pass")
    source = dict(
        trial=uid,
        capture_sha256=row["capture_sha256"],
        assets_revision=((row.get("runtime") or {}).get("roboassets") or {}).get("commit"),
    )
    # New stock and layout choices use today's sampler. An explicit kitchen,
    # specimen or model substitution belongs to the original task request.
    recipe = tasks.shuffle(
        row["seed"], row["task"], object_key=row["object"], **overrides(row["design"])
    )
    settings = dict(
        seed=row["seed"],
        object=row["object"],
        fixed_object=True,
        design=recipe["design"],
        demo=demo,
    )
    return run(workspace, recipe["scene"], row["task"], "teacher", settings, _repeat_of=source)


def run(workspace, scene, task, control, record, *, _repeat_of=None):
    if not isinstance(record, dict) or record.keys() - {
        "seed",
        "object",
        "fixed_object",
        "design",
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
    kitchen = manipulation_control(scene, task) == "teacher"
    demo = record.get("demo", kitchen)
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
    if kitchen:
        if (
            record.keys() - {"seed", "demo", "design", "object", "fixed_object"}
            or not {"seed", "object", "design"} <= record.keys()
        ):
            raise ValueError("Expected a shuffled pickup and onboard and wrist cameras")
        spec.update(
            seed=record["seed"], design=record["design"], object=record["object"], cooking=True
        )
        if "fixed_object" in record:
            spec["fixed_object"] = record["fixed_object"]
    elif record.keys() & {"seed", "design", "object", "fixed_object"}:
        raise ValueError("Only pickup trials accept a seed")
    elif task == "inspection":
        spec.update(mount=record.get("mount", "left"), target=record.get("target"))
    elif control == "follow":
        spec.update(mount=record.get("mount", "front"))
    if kitchen:
        # Resolve camera and export code alongside the controller. A multi-
        # station rollout can take long enough for the checkout to change.
        from .kitchen import action_info
        from .kitchen.cameras import POLICY_CAMERAS, POLICY_OVERSCAN_PX, covered, save_thumbnail
        from .kitchen.ingredients import placed_produce, placed_swaps
        from .lerobot_export import DEPTH_LIMIT_M, DEPTH_MIN_M

        if demo:
            from .kitchen.review import render
    elif demo:
        from .sensor_demo import render

    provenance = {"runtime": pickup_runtime()} if kitchen else {}
    if _repeat_of is not None:
        provenance["repeat_of"] = _repeat_of
    episode = recording(spec)
    s, row, actions, outcome = episode
    diagnostic = s.action == "fixture_effort"
    installed = [] if diagnostic else [m.name for m in s.base.asset.sensors]
    size = (width, width * 5 // 8)
    if kitchen:
        installed = list(POLICY_CAMERAS)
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
        _write(raw / "manifest.json", dict(format=FORMAT, spec=spec, id=uid, **provenance))
        root = Path(tmp) / "run"
        capture(
            raw,
            root,
            rate=rate,
            select=selected,
            room_camera=room,
            policy_size=size,
            overscan_px=POLICY_OVERSCAN_PX if kitchen else 0,
            min_depth_m=DEPTH_MIN_M if kitchen else 0,
            max_depth_m=DEPTH_LIMIT_M if kitchen else 0,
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
            **provenance,
            robot=None if diagnostic else trial["robot"],
            instruction=row["instruction"],
            passed=outcome["passed"],
            method=outcome.get("method", s.action),
            channels=channels,
            steps=len(actions),
            hz=s.hz,
            capture_sha256=sha256(root / "manifest.json"),
        )
        if kitchen:
            save_thumbnail(root, trial)

            summary["task_steps"] = list(task_steps(task))
            if produce := placed_produce(s.places, spec["design"]):
                summary["placed_produce"] = produce
            if swaps := placed_swaps(s.places, spec["design"]):
                summary["placed_swaps"] = swaps
            summary.update(action_info(s.bench, s.arrays["q"]))
            if "expert" in outcome:
                summary["expert"] = outcome["expert"]
            summary["station"] = getattr(s.bench, "pickup_support", s.bench.support)
            summary.update(step_metadata(outcome))
            if "effects" in outcome:
                for field in ("appliance", "controls", "effects"):
                    summary[field] = outcome[field]
            if "route" in outcome:
                summary.update(route=outcome["route"], bodies=list(s.bench.bodies))
            if "step_ticks" in outcome and s.component and s.bench.bodies:
                (payload,) = s.bench.bodies
                pickup = next(p for p in s.places if p.name == payload)
                summary.update(pickup_position_m=list(pickup.center), payload=payload)
                if "base_excursion_m" in outcome:
                    summary["base_excursion_m"] = outcome["base_excursion_m"]
            if s.component:
                summary["handle_position_m"] = s.bench.initial_handle.tolist()
                if s.component[1].pivot is not None:
                    summary["initial_angle_rad"] = s.bench.opening
                elif s.bench.closing:
                    summary["initial_opening_m"] = s.bench.opening
            else:
                pickup = next(p for p in s.places if p.name == s.bench.item)
                summary["pickup_position_m"] = list(pickup.center)
            if s.bench.destination:
                summary["destination"] = s.bench.destination
                summary["destination_position_m"] = list(
                    getattr(s.bench, "landing", s.bench.receiver.center)
                )
            if hasattr(s.bench, "placement_side"):
                summary["placement_side"] = s.bench.placement_side

            summary.update(
                item=s.bench.item,
                covered=covered(trial, s.bench.item, s.bench.items),
            )
        summary["vla"] = _eligible(summary)
        data = dict(
            outcome=outcome,
            dt_s=1 / s.hz,
            stride=1,
            motion=replay_motion(s, len(actions)),
            instances=[_instance(p, s.rig if p.name == s.base.name else None) for p in s.places],
            settings=dict(record, demo=demo, room=room, sensors=selected, rate=rate, width=size[0]),
            frames=[f["tick"] for f in frames],
            action=s.action,
            commands=actions.tolist(),
            labels={v: k for k, v in trial.get("instances", {}).items()},
            joints=trial.get("joints", []),
            visibility=[{k: f["sensors"][k]["visible_pixels"] for k in cameras} for f in frames],
        )
        _write(root / "replay.json", data)
        summary["replay_sha256"] = sha256(root / "replay.json")
        # A long household run can have over a million link poses. Save a
        # small view for the player without losing any native replay ticks.
        if "route" in outcome and (view := _player(data)) is not data:
            _write(root / "player.json", view)
            summary["player_sha256"] = sha256(root / "player.json")
        _write(root / "summary.json", summary)
        if demo:
            render(root)
        root.rename(destination)
    return uid


def _check_kitchen_demo(root, row, capture):
    from PIL import Image

    from .kitchen.review import SIZE, VIEWS

    dest = root / "demo/kitchen"
    videos = _videos(root)
    if set(videos) != set(VIEWS) or not all(videos.values()):
        raise ValueError("Incomplete kitchen demo")
    demo = _read(dest, "manifest.json")
    if demo["capture_sha256"] != row["capture_sha256"]:
        raise ValueError("Kitchen demo belongs to a different recording")
    track = demo["trials"]["0"]
    cameras = track["cameras"]
    if (
        tuple(cameras) != VIEWS
        or any((c["width"], c["height"]) != SIZE for c in cameras.values())
        or demo["rate"] != capture["config"]["rate"]
        or [f["tick"] for f in track["frames"]]
        != [f["tick"] for f in capture["trials"][0]["frames"]]
    ):
        raise ValueError("Expected four synchronized HD cameras")
    with Image.open(_file(dest, "preview.webp"), formats=["WEBP"]) as image:
        image.seek(image.n_frames - 1)
        image.load()
    for name in VIEWS:
        _file(dest, f"video/{name}.mp4", videos[name])


def ensure_kitchen_demo(workspace, uid):
    """Render a missing demo from the saved trajectory, keeping the trial and policy data intact."""
    from .kitchen.review import render

    root = _path(workspace, uid)
    row = _summary(root)
    if row["control"] != "teacher" or not row.get("cooking"):
        raise ValueError("Expected a saved kitchen recording")
    capture = _read(root, "manifest.json", row["capture_sha256"])
    _file(root, "source/manifest.json", capture["source_sha256"])
    _file(root, "replay.json", row["replay_sha256"])
    dest = root / "demo/kitchen"
    if dest.resolve() != dest:
        raise ValueError("Invalid kitchen demo path")
    if dest.exists():
        # Never replace existing media, including a partial or unrelated copy.
        try:
            _check_kitchen_demo(root, row, capture)
        except (KeyError, IndexError, TypeError, OSError, EOFError, ValueError) as exc:
            raise ValueError(f"Invalid kitchen demo for {uid} ({exc})") from exc
        return False
    render(root)
    # Publishing the demo inside an existing trial does not change the
    # episodes directory timestamp used by a running viewer's list cache.
    os.utime(root.parent)
    return True


def _player(data):
    """For long routes, send the poses at every captured image instead of every physics tick."""
    frames = data["frames"]
    if len(frames) < 2 or data.get("stride", 1) != 1:
        return data
    stride = frames[1] - frames[0]
    if (
        stride <= 1
        or frames != list(range(0, len(data["commands"]) + 1, stride))
        or frames[-1] != len(data["commands"])
    ):
        return data
    return dict(
        data,
        stride=stride,
        motion={key: values[::stride] for key, values in data["motion"].items()},
    )


def _appliance_phases(summary, data):
    """Read half-open intervals from the recorded poses and completed goals."""
    outcome = data.get("outcome", {})
    if not outcome.get("passed"):
        return
    # LiquidDisplay raises the stream from its stowed position only while
    # dispensing. Use both saved heights since a shut-off trial starts open.
    for source, name in (("sink", "water"), ("espresso_machine", "espresso")):
        poses = data.get("motion", {}).get(source + ".liquid_stream", ())
        heights = np.array([pose[11] for pose in poses])
        levels = np.unique(heights)
        if len(levels) != 2:
            continue
        raised = heights == levels[-1]
        edges = np.flatnonzero(np.diff(raised, prepend=False, append=False))
        for start, end in (edges * data.get("stride", 1)).reshape(-1, 2).tolist():
            yield dict(phase=name, start=start, end=end)

    ticks = outcome.get("step_ticks") or []
    effects = outcome.get("effects") or {}
    task = summary.get("task")
    if task in ("heat_breakfast", "prepare_breakfast") and len(ticks) >= 7:
        # GO and the end of heating precede the five unloading goals.
        bounds, phases = ticks[-7:-5], ("heat",)
        duration = effects.get("heating_s")
    elif task in ("wash_dinner_plate", "clean_after_dinner") and len(ticks) >= 5:
        # Start, spray check, rinse, dry, stop. The spray check is mid-wash.
        bounds, phases = [ticks[-5], *ticks[-3:]], ("wash", "rinse", "dry")
        duration = effects.get("cycle_s")
    else:
        return
    if (
        not duration
        or not all(type(t) is int and t >= 0 for t in bounds)
        or any(a >= b for a, b in zip(bounds, bounds[1:]))
        or bounds[-1] - bounds[0] != round(duration * summary.get("hz", 0))
    ):
        return
    for phase, start, end in zip(phases, bounds[:-1], bounds[1:], strict=True):
        yield dict(phase=phase, start=start, end=end)


def read(workspace, uid, sensors, *, player=False):
    root = _path(workspace, uid)
    summary = _summary(root)
    if player and summary.get("player_sha256"):
        _file(root, "replay.json", summary["replay_sha256"])
        data = _read(root, "player.json", summary["player_sha256"])
    else:
        data = _read(root, "replay.json", summary["replay_sha256"])
        if player:
            data = _player(data)
    _file(root, "manifest.json", summary["capture_sha256"])
    outcome = data.get("outcome", {})
    data.update(step_metadata(outcome))
    if player:
        phases = list(_appliance_phases(summary, data))
        if phases:
            data["appliance_phases"] = phases
    if len(outcome.get("workpieces", ())) > 1 and outcome.get("step_ticks"):
        # Some grasps include washes or tool strokes. Use the same release
        # boundaries as camera coverage, even for previously saved episodes.
        from .kitchen.cameras import placement_ticks

        ends = placement_ticks(outcome)
        if ends and all(t is not None for t in ends):
            data["workpiece_ends"] = ends
    item = sensors.register(root)
    try:
        videos = list(_videos(root))
    except (ValueError, OSError, KeyError, TypeError):
        videos = []
    return {**summary, **data, "sensors": item, "videos": videos}


def _observation(root, frame):
    if type(frame["tick"]) is not int or frame["tick"] < 0:
        raise ValueError("Invalid observation tick")
    name = f"000/{frame['tick']:06}.npz"
    if frame["file"] != name:
        raise ValueError("Invalid observation index")
    return _file(root, "observations/" + name, frame["observation_sha256"])


def _samples(root, frames, channels):
    """Pair the previous observation with the efforts stored in the next frame."""
    previous = None
    for i, frame in enumerate(frames):
        with np.load(_observation(root, frame), allow_pickle=False) as sample:
            if previous is not None:
                actions = sample["previous_action"]
                if len(actions) != frame["tick"] - frames[i - 1]["tick"]:
                    raise ValueError("Action length differs from tick interval")
            current = None
            if i + 1 < len(frames):
                current = {k: sample[k] for k in channels if k != "previous_action"}
        if previous is not None:
            yield previous, actions
        previous = current


def vla_pairs(workspace, uid):
    """Return one episode's manifest and a single-pass iterator of native observation/action pairs."""
    root = _path(workspace, uid)
    summary = _summary(root)
    if not summary["vla"]:
        raise ValueError("A VLA export requires a passing manipulation trial with RGB")
    doc = _read(root, "manifest.json", summary["capture_sha256"])
    trial = doc["trials"][0]
    frames = trial["frames"]
    if len(frames) < 2:
        raise ValueError("A VLA recording needs an observation and a following command")
    summary.update(step_metadata(trial["outcome"]))
    pairs = [
        dict(
            observation=f"observations/{i:06}.npz",
            action=f"actions/{i:06}.npy",
            tick=before["tick"],
            end_tick=after["tick"],
        )
        for i, (before, after) in enumerate(pairwise(frames))
    ]
    meta = dict(
        format="roboscenario.vla-pairs/1",
        trial=uid,
        **{
            k: summary[k]
            for k in (
                "scene",
                "task",
                "task_steps",
                "step_ticks",
                "route",
                "bodies",
                "step_targets",
                "payload",
                "appliance",
                "controls",
                "effects",
                "base_excursion_m",
                "step_count",
                "item",
                "seed",
                "design",
                "placed_produce",
                "placed_swaps",
                "object",
                "destination",
                "destination_position_m",
                "placement_side",
                "action_mode",
                "expert",
                "torso_locked",
                "base_travel_m",
                "station",
                "pickup_position_m",
                "handle_position_m",
                "initial_opening_m",
                "initial_angle_rad",
            )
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
        cameras=[k.removesuffix("_rgb") for k in summary["channels"] if k.endswith("_rgb")],
        pairs=pairs,
    )
    source = _read(root, "source/manifest.json", doc["source_sha256"])
    for key in ("runtime", "repeat_of"):
        if key in source:
            meta[key] = source[key]
    if "action_mode" in meta:
        meta.update(
            action_columns(
                meta["action_mode"], meta["joints"], torso_locked=meta.get("torso_locked", False)
            )
        )
    return meta, _samples(root, frames, summary["channels"])


def _write_pairs(archive, meta, samples):
    chunks = []
    for pair, (observation, actions) in zip(meta["pairs"], samples, strict=True):
        buf = io.BytesIO()
        np.savez_compressed(buf, **observation)
        archive.writestr(pair["observation"], buf.getvalue())
        with archive.open(pair["action"], "w") as stream:
            np.save(stream, actions, allow_pickle=False)
        if "action_mode" in meta:
            chunks.append(actions)
    if chunks:
        values = np.concatenate(chunks)
        if values.shape != (meta["pairs"][-1]["end_tick"], len(meta["joints"])):
            raise ValueError("Invalid action sequence")
        meta["active_actions"] = "active_actions.npy"
        with archive.open(meta["active_actions"], "w") as stream:
            np.save(stream, values[:, meta["active_indices"]], allow_pickle=False)
    archive.writestr("manifest.json", json.dumps(meta, allow_nan=False))


def _write_capture(archive, root):
    summary = _summary(root)
    doc = _read(root, "manifest.json", summary["capture_sha256"])
    trial = doc["trials"][0]
    for name, digest in [
        ("source/manifest.json", doc["source_sha256"]),
        ("manifest.json", summary["capture_sha256"]),
        ("trajectory/000.npz", trial["trajectory_sha256"]),
        ("replay.json", summary["replay_sha256"]),
    ]:
        archive.write(_file(root, name, digest), name)
    for frame in trial["frames"]:
        name = frame["file"]
        archive.write(_observation(root, frame), "observations/" + name)
        archive.write(
            _file(root, "evaluation/" + name, frame["evaluation_sha256"]), "evaluation/" + name
        )


def export(workspace, uid, kind):
    """Export verification files or consecutive observation and next-command pairs."""
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        if kind == "vla":
            _write_pairs(archive, *vla_pairs(workspace, uid))
        elif kind == "capture":
            _write_capture(archive, _path(workspace, uid))
        else:
            raise ValueError("Unknown recording export")
    return output.getvalue()
