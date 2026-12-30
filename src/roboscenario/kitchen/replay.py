"""Verify an unmodified VLA episode by applying its commands from one reset."""

import io
import json
from zipfile import BadZipFile, ZipFile

import numpy as np

from .. import lerobot_export, tasks
from ..runtime import pickup_runtime
from . import action_info, trials
from .outcomes import score
from .station import build_station


def _read(archive, runtime):
    meta = json.loads(archive.read("manifest.json"))
    joints = lerobot_export._contract(meta)
    source = meta.get("runtime") or {}
    for package in ("roboassets", "robophysics"):
        recorded = (source.get(package) or {}).get("commit")
        installed = runtime[package]["commit"]
        if not recorded or recorded != installed:
            raise ValueError(
                f"{package} recording revision {recorded or 'unknown'} differs from "
                f"{installed}. Use the original recording environment for physics replay."
            )
    if type(meta["seed"]) is not int or not 0 <= meta["seed"] < 2**32:
        raise ValueError("Expected a recorded kitchen seed")
    spec = tasks.resolve(meta["task"], meta["object"], meta["seed"])
    if spec["room"] != meta["scene"] or spec["design"] != meta["design"]:
        raise ValueError("The saved kitchen differs from the current task setup")

    active = lerobot_export._active_commands(archive, meta)
    commands, states = [], []
    for i, pair in enumerate(meta["pairs"]):
        commands.append(lerobot_export._efforts(archive, meta, i, pair, active))
        with np.load(io.BytesIO(archive.read(pair["observation"])), allow_pickle=False) as obs:
            state = np.stack((obs["q"], obs["v"]))
            if state.shape != (2, len(joints)) or not np.isfinite(state).all():
                raise ValueError(f"Invalid joint observation at frame {i}")
            states.append(state)
    return meta, spec, np.concatenate(commands), np.stack(states)


def verify_pairs(path):
    """Re-simulate native efforts without using the teacher or changing the archive."""
    runtime = pickup_runtime(include_graphics=False)
    try:
        with ZipFile(path) as archive:
            meta, spec, commands, states = _read(archive, runtime)
    except (BadZipFile, EOFError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid kitchen VLA episode: {exc}") from exc
    station = build_station(meta["seed"], **spec)
    if list(station.model.joint_names) != meta["joints"]:
        raise ValueError("The recording uses a different joint order")
    data = trials.execute(station, efforts=commands)
    if not np.array_equal(data["effort"], commands):
        raise ValueError("Applied efforts differ from the saved commands")
    ticks = np.arange(len(states)) * lerobot_export.TICKS
    for column, key in enumerate(("q", "v")):
        mismatch = np.flatnonzero(np.any(data[key][ticks] != states[:, column], axis=1))
        if len(mismatch):
            raise ValueError(f"Replay {key} differs at observation tick {ticks[mismatch[0]]}")
    outcome = score(station, data)
    if not outcome["passed"]:
        raise ValueError(f"Replay failed: {outcome['failure']}")
    mode = action_info(station, data["q"])
    measured = {**mode, **outcome}
    for field in ("step_ticks", "step_targets", "route", "effects", *mode):
        if field in meta and measured.get(field) != meta[field]:
            raise ValueError(f"Replay differs from the recording in {field}")
    return dict(
        trial=meta["trial"],
        action=meta["task"],
        seed=meta["seed"],
        scene=meta["scene"],
        control="recorded_efforts",
        observations_checked=len(states),
        control_ticks=len(commands),
        recorded=meta["runtime"],
        replayed=runtime,
        outcome=outcome,
        **mode,
    )
