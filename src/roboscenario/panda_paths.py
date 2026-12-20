"""Record Python-controlled Panda paths as directly readable VLA datasets."""

import inspect
import json
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from . import panda_physics as panda
from . import panda_sort, panda_vla, vla
from .camera_rig import panda_views
from .panda_scene import _GOALS, PandaScene, _commands, _geometry, _mesh, _seed
from .room_rgbd_capture import local_file

_SPLITS = ("train", "development", "test")


def _groups(schedule, count):
    """Reconstruct every expected control run, independent of the observed outcomes."""
    sizes, sampling = schedule["layouts"], schedule["sampling"]
    goals, paths = sampling["goals"], sampling["paths"]
    seed = _seed(schedule["seed"])
    first = sampling["path_seed"]
    if first is not None:
        _seed(first)
    reserved = schedule["reserved_goal"]
    task = schedule["task"]
    if (
        task not in _GOALS
        or schedule["revision"] != (3 if task in ("transfer", "sort") else 1)
        or set(sizes) != set(_SPLITS)
        or any(type(v) is not int or v < 0 for v in sizes.values())
        or not sum(sizes.values())
        or type(paths) is not int
        or paths < 1
        or (first is None and (sampling["program"] != "interactive" or paths != 1))
        or not isinstance(goals, list)
        or not goals
        or len(set(goals)) != len(goals)
        or any(goal not in _GOALS[task] for goal in goals)
        or (
            reserved is not None
            and (
                reserved not in goals
                or not (
                    (task == "transfer" and reserved != "still")
                    or (task == "sort" and reserved in panda_sort.ORDERED)
                )
            )
        )
        or type(sampling["physics_hz"]) is not int
        or sampling["physics_hz"] not in panda.PHYSICS_HZ
        or not isinstance(sampling["program"], str)
        or not sampling["program"].strip()
    ):
        raise ValueError("Invalid Panda path schedule, goals or split")
    # A hold has no route to vary. Never inflate the data with identical holds.
    per_layout = sum(1 if g in ("still", "hold") else paths for g in goals)
    if count is not None and sum(sizes.values()) * per_layout != count:
        raise ValueError("Incomplete Panda path schedule")
    index = 0
    for split in _SPLITS:
        for _ in range(sizes[split]):
            case = f"layout-{seed + index}"
            group = {}
            for goal in goals:
                for j in range(1 if goal in ("still", "hold") else paths):
                    group[f"{case}-{goal}-p{j}"] = {
                        "case": case,
                        "layout_seed": seed + index,
                        "layout_split": split,
                        "split": "test" if goal == reserved else split,
                        "goal": goal,
                        "instruction": _GOALS[task][goal],
                        **(
                            {"mesh": _mesh(seed + index, sampling["geometry"]["mesh"])}
                            if task == "mug"
                            else {}
                        ),
                        "control": False,
                        "path_index": j,
                        "path_seed": None if first is None else first + index * paths + j,
                    }
            yield group
            index += 1


def _plan(
    seed, sizes, goals, paths, path_seed, reserved, program, size, views, physics_hz, task, geometry
):
    schedule = {
        "task": task,
        "revision": 3 if task in ("transfer", "sort") else 1,
        "seed": seed,
        "layouts": sizes,
        "reserved_goal": reserved,
        "sampling": {
            "goals": list(goals),
            "paths": paths,
            "path_seed": path_seed,
            "program": program,
            "physics_hz": physics_hz,
            **({"geometry": geometry} if geometry else {}),
        },
    }
    next(_groups(schedule, None))
    if type(size) is not int or not 32 <= size <= 512:
        raise ValueError("Choose a square image size from 32 to 512")
    plan = {
        "format": vla.PATH_FORMAT,
        "schedule": schedule,
        "contract": vla._contract(schedule),
        "size": size,
        "cameras": [v.description(size) for v in views],
    }
    # Normalize mount tuples before persisting or comparing a resumed plan.
    plan = json.loads(json.dumps(plan, allow_nan=False))
    vla._views(plan)
    return plan


def _check_plan(directory, doc):
    raw = local_file(directory, "plan.json").read_bytes()
    if sha256(raw).hexdigest() != doc["source_sha256"] or json.loads(raw) != {
        k: v for k, v in doc.items() if k not in {"episodes", "source_sha256"}
    }:
        raise ValueError("Path generation plan changed")


def _check_asset(plan, asset):
    expected = plan["schedule"]["sampling"].get("geometry", {})
    actual = _geometry(
        plan["schedule"]["task"], asset, expected.get("mesh"), expected.get("cabinet")
    )
    if expected != actual:
        raise ValueError("LIBERO asset differs from the path generation plan")


def _open(directory, plan, resume=False):
    path = Path(directory)
    if path.exists() and not resume:
        raise FileExistsError(f"Choose a fresh path dataset directory: {path}")
    if not path.exists():
        path.mkdir(parents=True)
        for folder in ("trajectories", "evaluation"):
            (path / folder).mkdir()
        panda.atomic_json(path / "plan.json", plan)
    source = local_file(path, "plan.json")
    if json.loads(source.read_bytes()) != plan:
        raise ValueError("Resume requires the same path generation plan")
    for name in ("trajectories", "evaluation"):
        folder = path / name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Expected local path archive directories")
    return path, {**plan, "source_sha256": panda.digest(source), "episodes": {}}


def _store(path, folder, key, arrays, previous):
    # A worker may have finished a file just before an interruption. Only
    # reuse that file when its entire contents match this execution.
    file = path / folder / (key + ".npz")
    if previous is None and file.exists():
        previous = panda.digest(local_file(path, f"{folder}/{key}.npz"))
    return panda_vla._store(path, folder, key, arrays, previous)


def _record(scene, path, key, identity, expected=None):
    scene._check_length()
    if (scene.goal, scene.seed) != (identity["goal"], identity["layout_seed"]):
        raise ValueError("A program cannot change its assigned goal or layout")
    trace = scene.trace()
    metrics = scene._score(trace)
    start = scene._start_hash()
    inputs = {k: trace.pop(k) for k in ("time", "action", "rgb", *vla.PROPRIO)}
    result = {
        **identity,
        "status": "success" if metrics["success"] else "failure",
        "measurements": metrics,
        "steps": scene.steps,
        "start": start,
        "view_start": panda_vla._view_start(scene._recording.first_frame),
        "sha256": sha256(inputs["action"].tobytes()).hexdigest(),
        "trajectory_sha256": _store(
            path, "trajectories", key, inputs, expected["trajectory_sha256"] if expected else None
        ),
        "evaluation_sha256": _store(
            path, "evaluation", key, trace, expected["evaluation_sha256"] if expected else None
        ),
    }
    if expected is not None and expected != result:
        raise ValueError(f"{key} replay differs from path identity, controls or score")
    return result


def _publish(path, doc):
    _check_plan(path, doc)
    vla._check_schedule(doc)
    panda.atomic_json(path / "progress.json", doc)
    (path / "progress.json").replace(path / "manifest.json")
    return vla.summary(doc)


def _save(scene, directory, split):
    original = scene._layout_splits.get(scene.seed, "train")
    if scene.goal == scene._reserved_goal:
        original = "test"
    if split is None:
        split = original
    if split not in _SPLITS:
        raise ValueError("Use train, development or test")
    if _SPLITS.index(split) < _SPLITS.index(original):
        raise ValueError(f"A held-out {original} path cannot be saved as {split}")
    scene._check_length()
    plan = _plan(
        scene.seed,
        {s: int(s == split) for s in _SPLITS},
        [scene.goal],
        1,
        None,
        None,
        "interactive",
        scene.size,
        scene.views,
        scene.physics_hz,
        scene.task,
        scene._geometry,
    )
    _check_asset(plan, scene._asset)
    path, doc = _open(directory, plan)
    key, identity = next(iter(next(_groups(plan["schedule"], 1)).items()))
    doc["episodes"][key] = _record(scene, path, key, identity)
    return _publish(path, doc)


def _sample(scene, seed):
    scene.follow(scene.sample_path(seed))


def _scene(plan, identity, asset):
    sampling = plan["schedule"]["sampling"]
    geometry = sampling.get("geometry", {})
    scene = PandaScene(
        seed=identity["layout_seed"],
        goal=identity["goal"],
        task=plan["schedule"]["task"],
        asset=asset,
        mesh=geometry.get("mesh"),
        cabinet=geometry.get("cabinet"),
        size=plan["size"],
        views=vla._views(plan),
        physics_hz=sampling["physics_hz"],
    )
    if scene._geometry != geometry:
        raise ValueError("Changed path geometry")
    return scene


def load_path(directory, episode, *, frame=0, asset=None, policy=None):
    """Restore a Python path at an observation and return (live scene, remaining controls).

    Rebuild the simulation by executing the recorded prefix, without importing
    the controller. Frame t precedes action t. The returned commands are an
    editable copy. Supply a policy run directory to branch from its motion.
    """
    doc, digest = vla._manifest(directory)
    if doc["format"] != vla.PATH_FORMAT:
        raise ValueError("Expected a dataset from PandaScene.save or generate_paths")
    if episode not in doc["episodes"]:
        raise ValueError("Unknown path episode")
    row = doc["episodes"][episode]
    if policy is None:
        trace = vla._trajectory(directory, episode, row, doc["size"], len(doc["cameras"]))
        if sha256(trace["action"].tobytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"{episode} path controls changed")
        extra = vla._archive(directory, "evaluation", episode, row["evaluation_sha256"])
        if trace.keys() & extra.keys():
            raise ValueError("Overlapping evaluation and trajectory channels")
        trace.update(extra)
    else:
        from . import panda_rollout

        trace = panda_rollout._trace(policy, episode, doc, digest)
    commands = _commands(trace["action"])
    if type(frame) is not int or not 0 <= frame <= len(commands):
        raise ValueError(f"Choose a frame from 0 to {len(commands)}")
    _check_asset(doc, asset)
    scene = _scene(doc, row, asset)
    recording = scene._recording
    if (
        scene._start_hash() != row["start"]
        or panda_vla._view_start(recording.first_frame) != row["view_start"]
    ):
        raise ValueError(f"{episode} recording start differs")
    if frame:
        scene.follow(commands[:frame])
    for name in recording.history[0]:
        actual = np.stack([obs[name] for obs in recording.history])
        if name not in trace or not np.array_equal(actual, trace[name][: frame + 1]):
            raise ValueError(f"{episode} {name} replay mismatch")
    if frame and not np.array_equal(recording.efforts, trace["effort"][:frame]):
        raise ValueError(f"{episode} effort replay mismatch")
    scene._layout_splits = {r["layout_seed"]: r["layout_split"] for r in doc["episodes"].values()}
    scene._reserved_goal = doc["schedule"]["reserved_goal"]
    return scene, commands[frame:].copy()


def _job(job):
    path, plan, key, identity, program, expected, asset = job
    try:
        scene = _scene(plan, identity, asset)
        if expected is None:
            program(scene, identity["path_seed"])
        else:
            trajectory = vla._trajectory(path, key, expected, plan["size"], len(plan["cameras"]))
            scene.follow(trajectory["action"])
        return key, _record(scene, path, key, identity, expected)
    except Exception as exc:
        if expected is not None:
            raise
        return key, {**identity, "status": "error", "error": f"{type(exc).__name__}: {exc}"}


def _jobs(jobs, workers):
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive worker count")
    if workers == 1:
        yield from map(_job, jobs)
    else:
        with ProcessPoolExecutor(min(len(jobs), workers), mp_context=get_context("spawn")) as pool:
            yield from pool.map(_job, jobs)


def _program_name(program):
    name = getattr(program, "__qualname__", type(program).__qualname__)
    try:
        source = inspect.getsource(program)
    except (OSError, TypeError):
        return name
    return name + "@" + sha256(source.encode()).hexdigest()


def generate_paths(
    directory,
    *,
    seed=0,
    train=1,
    development=0,
    test=0,
    task="transfer",
    asset=None,
    mesh=None,
    cabinet=None,
    goals=None,
    paths=2,
    path_seed=0,
    reserved_goal=None,
    program=None,
    program_id=None,
    size=96,
    views=None,
    physics_hz=500,
    workers=1,
    resume=False,
):
    """Execute program(scene, path_seed) once per planned path from a fresh reset.

    With no program, execute the task's seeded path sampler. Each outcome
    is independently measured. A failed grip stays in the dataset. A program
    or simulation exception leaves progress.json and blocks publication.
    """
    if program is None:
        program = _sample
    if not callable(program):
        raise ValueError("Expected a program(scene, path_seed) function")
    _seed(path_seed)
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive worker count")
    geometry = _geometry(task, asset, mesh, cabinet)
    if goals is None:
        goals = _GOALS[task]
    if isinstance(goals, str):
        goals = [goals]
    sizes = {"train": train, "development": development, "test": test}
    plan = _plan(
        seed,
        sizes,
        goals,
        paths,
        path_seed,
        reserved_goal,
        program_id or _program_name(program),
        size,
        panda_views(size) if views is None else views,
        physics_hz,
        task,
        geometry,
    )
    path, doc = _open(directory, plan, resume)
    progress = path / "progress.json"
    if (path / "manifest.json").exists():
        return audit_paths(path, workers=workers, asset=asset)
    previous = {}
    if progress.exists():
        partial = json.loads(local_file(path, "progress.json").read_bytes())
        _check_plan(path, partial)
        previous = partial["episodes"]
        doc["episodes"] = previous.copy()
    jobs = []
    for group in _groups(plan["schedule"], None):
        for key, identity in group.items():
            old = previous.get(key)
            if old is not None and old["status"] == "error":
                old = None
            jobs.append((path, plan, key, identity, program, old, asset))
    errors = []
    for key, row in _jobs(jobs, workers):
        doc["episodes"][key] = row
        if row["status"] == "error":
            errors.append(key)
        panda.atomic_json(progress, doc)
    if errors:
        first = doc["episodes"][errors[0]]["error"]
        raise RuntimeError(
            f"{len(errors)} path errors, first at {errors[0]} ({first}). See {progress}"
        )
    _check_asset(plan, asset)
    return _publish(path, doc)


def audit_paths(directory, *, workers=1, asset=None):
    """Reconstruct all physics and views from the stored controls without running user code."""
    path = Path(directory)
    doc = vla.manifest(path)
    if doc["format"] != vla.PATH_FORMAT:
        raise ValueError("Expected a dataset from PandaScene.save or generate_paths")
    plan = json.loads(local_file(path, "plan.json").read_bytes())
    _check_asset(plan, asset)
    jobs = [
        (path, plan, key, identity, None, doc["episodes"][key], asset)
        for group in _groups(doc["schedule"], len(doc["episodes"]))
        for key, identity in group.items()
    ]
    for _ in _jobs(jobs, workers):
        pass
    _check_plan(path, doc)
    _check_asset(plan, asset)
    return vla.summary(doc)
