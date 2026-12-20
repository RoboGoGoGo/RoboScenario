"""Run policies on matched Panda resets with independent physical scoring."""

import json
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import panda_drawer, panda_mug, panda_paths, panda_sort, panda_vla, vla, vla_libero
from . import panda_physics as panda
from .camera_rig import PandaRig
from .panda_scene import _commands, _Recording
from .room_rgbd_capture import local_file

FORMAT = "roboscenario.panda-rollout/1"


def _selection(doc, split):
    if split not in ("development", "test"):
        raise ValueError("Choose a development or test layout split")
    # A reserved goal on a training layout has episode split 'test' but the
    # layout is familiar. Conversely development must never see a reserved goal.
    rows = {
        key: row
        for key, row in doc["episodes"].items()
        if row["layout_split"] == split
        and row["split"] == split
        and not row["control"]
        # More teacher paths must not change the weight of a test instruction.
        and row.get("path_index", 0) == 0
    }
    if not rows:
        raise ValueError(f"No {split} layouts in this collection")
    return rows


def _indices(doc, views):
    # A deliberate state-and-language baseline can request zero image inputs.
    if isinstance(views, (tuple, list)) and not views:
        return {}
    return vla._indices(doc, views)


def _header(doc, dataset_hash, name, checkpoint_sha256, split, views, replan_every):
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise ValueError("Choose a short policy name")
    if checkpoint_sha256 is not None and not re.fullmatch("[0-9a-f]{64}", checkpoint_sha256):
        raise ValueError("Invalid checkpoint SHA-256")
    vla._check_chunk(replan_every)
    return {
        "format": FORMAT,
        "dataset_sha256": dataset_hash,
        "source_sha256": doc["source_sha256"],
        "policy": name,
        "checkpoint_sha256": checkpoint_sha256,
        "task": doc["schedule"].get("task", "transfer"),
        "split": split,
        "views": list(_indices(doc, views)),
        "replan_every": replan_every,
    }


def _identity(row, reserved):
    group = "hold" if row["goal"] in {"hold", "still"} else "movement"
    if row["goal"] == reserved:
        group = "reserved"
    fields = ("case", "goal", "instruction", "start", "view_start")
    return {**{k: row[k] for k in fields}, "group": group}


def summary(run):
    """Count every attempt. A failed controller invocation is never a physical failure."""

    def counts(rows):
        c = Counter(r["status"] for r in rows)
        return {k: c[k] for k in ("success", "failure", "error")}

    rows = list(run["episodes"].values())
    return {
        "policy": run["policy"],
        "task": run["task"],
        "split": run["split"],
        "episodes": len(rows),
        **counts(rows),
        "groups": {
            g: counts(r for r in rows if r["group"] == g)
            for g in sorted({r["group"] for r in rows})
        },
    }


def _manifest(path, doc, dataset_hash):
    run = json.loads(local_file(path, "manifest.json").read_bytes())
    hdr = _header(
        doc,
        dataset_hash,
        run["policy"],
        run["checkpoint_sha256"],
        run["split"],
        run["views"],
        run["replan_every"],
    )
    rows = _selection(doc, run["split"])
    if run != {**hdr, "episodes": run["episodes"]} or run["episodes"].keys() != rows.keys():
        raise ValueError("Policy rollout differs from the dataset or split")
    for key, row in rows.items():
        result = run["episodes"][key]
        identity = _identity(row, doc["schedule"]["reserved_goal"])
        if any(result[k] != v for k, v in identity.items()):
            raise ValueError(f"{key} policy identity changed")
        if result["status"] == "error":
            if not result.get("error") or "sha256" in result or "measurements" in result:
                raise ValueError(f"{key} invalid policy error")
        elif (
            result["status"] not in {"success", "failure"}
            or result["measurements"]["success"] is not (result["status"] == "success")
            or not re.fullmatch("[0-9a-f]{64}", result["sha256"])
        ):
            raise ValueError(f"{key} inconsistent policy result")
    return run


def manifest(dataset, path):
    """Check metadata and membership against the exact export used for evaluation."""
    return _manifest(path, *vla._manifest(dataset))


def _trace(path, key, doc, digest):
    """Check the run and load one archived controller trace for playback."""
    run = _manifest(path, doc, digest)
    row = run["episodes"].get(key)
    if row is None or row["status"] == "error":
        raise ValueError("Missing policy trace")
    trace = vla._archive(path, "traces", key, row["sha256"])
    steps = panda_sort.horizon(row["goal"])
    size, n = doc["size"], len(doc["cameras"])
    if (
        trace["rgb"].shape != (steps + 1, n, size, size, 3)
        or trace["rgb"].dtype != np.uint8
        or trace["time"].shape != (steps + 1,)
        or trace["action"].shape != (steps, 4)
        or trace["tcp"].shape != (steps + 1, 3)
        or trace["camera_to_world_cv"].shape != (steps + 1, n, 4, 4)
    ):
        raise ValueError("Invalid policy trace")
    return trace


def _start(obs, camera, task):
    image = camera.capture(obs)
    initial = {**obs, "rgb": image.rgb, "depth": image.depth, "instance": image.instance}
    if task == "transfer":
        return panda.start_hash({k: np.asarray(v)[None] for k, v in initial.items()})
    return sha256(b"".join(np.asarray(initial[k]).tobytes() for k in sorted(initial))).hexdigest()


class _Trial(NamedTuple):
    path: Path
    key: str
    identity: dict
    config: dict
    case: dict
    asset: Path | None
    header: dict
    rig: tuple
    indices: dict
    factory: object
    expected: dict | None


def _setup(job):
    if job.config.get("format") == vla.PATH_FORMAT:
        scene = panda_paths._scene(job.config, job.case, job.asset)
        if scene._start_hash() != job.identity["start"]:
            raise ValueError(f"{job.key} physical start differs from path recording")
        recording = scene._recording
        recording.indices = job.indices
        case = {"layout": scene._scene}
    else:
        recording = _setup_collection(job)
        case = job.case
    if panda_vla._view_start(recording.first_frame) != job.identity["view_start"]:
        raise ValueError(f"{job.key} camera start differs from export")
    return recording, case


def _setup_collection(job):
    cfg, case, task = job.config, job.case, job.header["task"]
    targets = None
    if task == "transfer":
        env = panda._robot(
            cfg.get("pad_compliance"),
            cfg["substeps"],
            cfg.get("workcell"),
            cfg.get("rotation_method", "frozen"),
        )
        obs = panda.reset(env, case["layout"])
        camera = panda.Camera(env, cfg["camera"]["size"])
        camera.configure(case["layout"])
        targets = case["layout"]["targets"]
    else:
        module = panda_drawer if task == "drawer" else panda_mug
        env, camera, obs = module.setup(job.asset, case, cfg["physics_hz"])
    if _start(obs, camera, task) != job.identity["start"]:
        raise ValueError(f"{job.key} physical start differs from collection")
    rig = PandaRig(env, targets, cfg["camera"]["size"], job.rig)
    return _Recording(env, rig, obs, job.identity["instruction"], job.indices)


def _actions(value, count):
    actions = np.asarray(value)
    if actions.shape == (4,):
        actions = actions[None]
    if actions.ndim != 2 or not count <= len(actions) <= panda.STEPS:
        raise ValueError(f"Expected at least {count} finite XYZ and gripper commands")
    return _commands(actions)[:count]


def _execute(job):
    recording, case = _setup(job)
    interval = job.header["replan_every"]
    if job.factory is None:
        stored = vla._archive(job.path, "traces", job.key, job.expected["sha256"])
    else:
        policy = job.factory()
    task, goal = job.header["task"], job.identity["goal"]
    steps = panda_sort.horizon(goal)
    for step in range(0, steps, interval):
        count = min(interval, steps - step)
        if job.factory is None:
            value = stored["action"][step : step + count]
        else:
            value = policy(recording.observe())
        for action in _actions(value, count):
            recording.advance(action)
    trace = recording.trace()
    if task == "sort":
        metrics = panda_sort.score(trace, case["layout"], goal, recording.env.floor)
    elif task == "transfer":
        metrics = panda.measure(trace, case["layout"], goal, recording.env.floor)
    else:
        module = panda_drawer if task == "drawer" else panda_mug
        metrics = module.score(trace, goal)
    checksum = panda_vla._store(
        job.path, "traces", job.key, trace, job.expected["sha256"] if job.expected else None
    )
    return {
        **job.identity,
        "status": "success" if metrics["success"] else "failure",
        "measurements": metrics,
        "sha256": checksum,
    }


def _trial(job):
    if job.expected is not None:
        if _execute(job) != job.expected:
            raise ValueError(f"{job.key} rollout measurements differ from replay")
        return job.key, job.expected
    try:
        return job.key, _execute(job)
    except Exception as exc:
        # A bad action or simulator error cannot remove a layout from the denominator.
        return job.key, {**job.identity, "status": "error", "error": f"{type(exc).__name__}: {exc}"}


def _trials(jobs, workers):
    if workers == 1:
        yield from map(_trial, jobs)
        return
    with ProcessPoolExecutor(min(workers, len(jobs)), mp_context=get_context("spawn")) as pool:
        yield from pool.map(_trial, jobs)


def _prepare(source, dataset, doc, header, rows, asset):
    if doc["format"] == vla.PATH_FORMAT:
        if source is not None:
            raise ValueError("Python path datasets need no separate source collection")
        config = json.loads(local_file(dataset, "plan.json").read_bytes())
        panda_paths._check_asset(config, asset)
        return config, {
            k: ({"layout_seed": r["layout_seed"], "goal": r["goal"]}, asset)
            for k, r in rows.items()
        }
    if source is None:
        raise ValueError("Provide the original Panda collection before the VLA dataset")
    raw = local_file(source, "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != header["source_sha256"]:
        raise ValueError("Source manifest changed")
    src = json.loads(raw)
    cfg, task, schedule = src["config"], header["task"], doc["schedule"]
    if task == "transfer":
        if asset is not None:
            raise ValueError("Only mug and drawer collections use --asset")
        cases = panda.plan(schedule["seed"], revision=schedule["revision"], **schedule["layouts"])
        if cfg["cases"] != cases or cfg["schema"] != panda.SCHEMA:
            raise ValueError("Different package layouts")
        planned = {c["id"]: c for c in cases}
    else:
        supported, files, planned = vla_libero.prepare(src, asset)
        if supported != schedule:
            raise ValueError("Different LIBERO layouts")
    config = {k: v for k, v in cfg.items() if k != "cases"}
    cases = {}
    for key, row in rows.items():
        original = src["episodes"][key]
        if any(
            row[k] != original[k] for k in ("start", "sha256", "instruction", "control", "split")
        ):
            raise ValueError(f"{key} export differs from collection")
        if task == "transfer":
            case, file = planned[row["case"]], None
        else:
            case = planned[key][0]
            file = files if task == "drawer" else files[case["mesh"]]
        cases[key] = (case, file)
    return config, cases


def _process(source, dataset, path, doc, header, *, factory, asset, workers, previous):
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive worker count")
    if previous is None and path.exists():
        raise FileExistsError(f"Choose a fresh rollout directory: {path}")
    rows = _selection(doc, header["split"])
    config, cases = _prepare(source, dataset, doc, header, rows, asset)
    indices, rig = _indices(doc, header["views"]), vla._views(doc)
    jobs = []
    for key, row in rows.items():
        case, file = cases[key]
        jobs.append(
            _Trial(
                path,
                key,
                _identity(row, doc["schedule"]["reserved_goal"]),
                config,
                case,
                file,
                header,
                rig,
                indices,
                factory,
                previous["episodes"][key] if previous else None,
            )
        )
    if previous is None:
        path.mkdir(parents=True, exist_ok=False)
        (path / "traces").mkdir()
    run = {**header, "episodes": {}}
    for key, result in _trials(jobs, workers):
        run["episodes"][key] = result
        if previous is None:
            panda.atomic_json(path / "progress.json", run)
    if source is None:
        panda_paths._check_plan(dataset, doc)
        panda_paths._check_asset(config, asset)
    else:
        if header["task"] != "transfer":
            vla_libero.check_assets(config, asset)
        if panda.digest(local_file(source, "manifest.json")) != header["source_sha256"]:
            raise ValueError("Source changed during rollout")
    if panda.digest(local_file(dataset, "manifest.json")) != header["dataset_sha256"]:
        raise ValueError("Dataset changed during rollout")
    if previous is None:
        (path / "progress.json").replace(path / "manifest.json")
    return summary(run)


def evaluate(
    source,
    dataset,
    path=None,
    *,
    factory,
    name,
    checkpoint_sha256=None,
    split="test",
    views=None,
    replan_every=1,
    asset=None,
    workers=1,
):
    """Call factory() at each reset. The returned policy sees only current learner inputs.

    It returns an absolute XYZ and signed force vector or a [steps,4] chunk.
    Execute replan_every controls per observation, truncated at the episode end.
    Parallel workers require a picklable factory. Use a fresh output directory.
    For a Python path dataset, call evaluate(dataset, output, ...).
    """
    if path is None:
        source, dataset, path = None, source, dataset
    if not callable(factory):
        raise ValueError("Expected a policy factory")
    doc, dataset_hash = vla._manifest(dataset)
    header = _header(doc, dataset_hash, name, checkpoint_sha256, split, views, replan_every)
    return _process(
        source,
        dataset,
        Path(path),
        doc,
        header,
        factory=factory,
        asset=asset,
        workers=workers,
        previous=None,
    )


def replay(source, dataset, path=None, *, asset=None, workers=1, factory=None):
    """Re-simulate and check all traces. Pass a factory to also verify policy inference."""
    if path is None:
        source, dataset, path = None, source, dataset
    doc, dataset_hash = vla._manifest(dataset)
    previous = _manifest(path, doc, dataset_hash)
    if summary(previous)["error"]:
        raise ValueError("Cannot replay a run with policy or simulation errors")
    header = {k: v for k, v in previous.items() if k != "episodes"}
    return _process(
        source,
        dataset,
        Path(path),
        doc,
        header,
        factory=factory,
        asset=asset,
        workers=workers,
        previous=previous,
    )
