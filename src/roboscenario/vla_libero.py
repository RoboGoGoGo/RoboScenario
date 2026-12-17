"""Matched Panda trials that use local LIBERO geometry.

Only the collector and the replay worker need the XML or mesh files. The
schedule and language checks in the training reader use no external assets.
"""

from collections import Counter
from pathlib import Path

from . import panda_drawer as drawer
from . import panda_mug as mug
from . import panda_physics as panda
from .room_rgbd_capture import local_file, sha256

SCHEMAS = {"roboscenario.panda-drawer.v1": "drawer", "roboscenario.panda-mug.v1": "mug"}
TEACHER = {
    "drawer": ["fixture origin", "initial tcp"],
    "mug": ["annotated grasp sites", "mesh frame", "initial tcp"],
}


def cases(schedule):
    sizes = schedule["layouts"]
    seed, train, test = schedule["seed"], sizes["train"], sizes["test"]
    if (
        any(type(n) is not int for n in (seed, train, test))
        or schedule["reserved_goal"] is not None
        or sizes["development"] != 0
    ):
        raise ValueError("Invalid LIBERO trial split")
    if schedule["task"] == "drawer":
        yield from drawer._plan(seed, train, test)
    elif schedule["task"] == "mug":
        n = len(mug.GRASPS)
        if train % n or test % n:
            raise ValueError("Expected every mug geometry in each split")
        yield from mug.plan(seed, train // n, test // n)
    else:
        raise ValueError("Unknown Panda trial family")


def attempts(task, case):
    """Derive labels, controls and splits without consulting recorded outcomes."""
    commands = drawer.COMMANDS if task == "drawer" else mug.COMMANDS
    return {
        f"{case['seed']}-{mode}": {
            "case": f"layout-{case['seed']}",
            "layout_split": case["split"],
            "split": case["split"],
            "instruction": instruction,
            "goal": mode,
            "control": mode in {"overtravel", "weak", "handle"},
            **({"mesh": case["mesh"]} if task == "mug" else {}),
        }
        for mode, instruction in commands.items()
    }


def check_assets(cfg, asset):
    task = SCHEMAS[cfg["schema"]]
    if asset is None:
        name = "white_cabinet.xml" if task == "drawer" else "turbosquid_objects"
        raise ValueError(f"Use --asset with the local {name} used for collection")
    asset = Path(asset)
    if task == "drawer":
        files = asset
        matches = sha256(asset) == cfg["xml_sha256"]
    else:
        files = {k: local_file(asset, f"{k}/{k}_col.obj") for k in mug.GRASPS}
        matches = {k: sha256(f) for k, f in files.items()} == cfg["assets"]
    if not matches:
        raise ValueError("LIBERO asset differs from the source collection")
    return files


def prepare(src, asset):
    cfg = src["config"]
    task = SCHEMAS[cfg["schema"]]
    files = check_assets(cfg, asset)
    learner = ["rgb", "q", "v", "tcp", "instruction"]
    # A depth-enabled source can still produce the RGB-only VLA contract.
    if task == "mug" and cfg["learner_inputs"] == [*learner, "depth"]:
        learner.append("depth")
    if (
        cfg["camera"] != panda.camera_settings(96)
        or type(cfg["physics_hz"]) is not int
        or cfg["physics_hz"] not in panda.PHYSICS_HZ
        or cfg["teacher_inputs"] != TEACHER[task]
        or cfg["learner_inputs"] != learner
        or not cfg["cases"]
    ):
        raise ValueError("Unsupported LIBERO source configuration")
    counts = Counter(c["split"] for c in cfg["cases"])
    schedule = {
        "task": task,
        "seed": cfg["cases"][0]["seed"],
        "layouts": {k: counts[k] for k in ("train", "development", "test")},
        "reserved_goal": None,
    }
    if list(cases(schedule)) != cfg["cases"]:
        raise ValueError("Changed LIBERO trial schedule")
    planned = {
        key: (case, identity)
        for case in cfg["cases"]
        for key, identity in attempts(task, case).items()
    }
    if planned.keys() != src["episodes"].keys() or any(
        row.get("status") not in {"success", "failure"} for row in src["episodes"].values()
    ):
        raise ValueError("Incomplete or errored LIBERO trials")
    return schedule, files, planned


def replay(task, files, hz, case, identity, archive, expected):
    """Re-execute and compare every state, control, RGB-D frame and measurement."""
    module = drawer if task == "drawer" else mug
    actual = module._trial((files, case, identity["goal"], hz, archive, expected))
    if actual != expected:
        raise ValueError(f"{archive.stem} changed LIBERO trial outcome or identity")
    asset = files if task == "drawer" else files[case["mesh"]]
    env, _, _ = module.setup(asset, case, hz)
    return env, {
        **identity,
        "sha256": actual["sha256"],
        "start": actual["start"],
        "status": actual["status"],
        "measurements": actual["metrics"],
    }
