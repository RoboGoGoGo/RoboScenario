"""Verify an unmodified VLA episode by applying its commands from one reset."""

import io
import json
from zipfile import BadZipFile, ZipFile

import numpy as np

from .. import lerobot_export, tasks
from ..runtime import pickup_runtime
from . import action_info, trials
from .goals import step_metadata
from .ingredients import overrides, placed_produce, placed_swaps
from .outcomes import score
from .station import build_station


def _recorded_spec(meta):
    design = meta["design"]
    choices = overrides(design)
    spec = tasks.resolve(meta["task"], meta["object"], meta["seed"], **choices)
    if spec["room"] == meta["scene"]:
        if spec["design"] == design:
            return spec
        # Some RoboAssets revisions supported named produce before RoboScenario
        # began sampling it. Reconstruct the old sampler's complete design from
        # the seed. Never discard a recorded choice or accept a partial recipe.
        if not choices and "placed_produce" not in meta and "placed_swaps" not in meta:
            original = dict(spec["design"])
            recipe = dict(original["recipe"])
            recipe.pop("produce", None)
            original["recipe"] = recipe
            original.pop("ingredients", None)
            if original == design:
                return dict(spec, design=original)
    raise ValueError("The saved kitchen differs from the current task setup")


def _read(archive):
    meta = json.loads(archive.read("manifest.json"))
    joints = lerobot_export._contract(meta)
    runtime = pickup_runtime(replay=meta)
    if type(meta["seed"]) is not int or not 0 <= meta["seed"] < 2**32:
        raise ValueError("Expected a recorded kitchen seed")
    spec = _recorded_spec(meta)

    active = lerobot_export._active_commands(archive, meta)
    commands, states = [], []
    for i, pair in enumerate(meta["pairs"]):
        commands.append(lerobot_export._efforts(archive, meta, i, pair, active))
        with np.load(io.BytesIO(archive.read(pair["observation"])), allow_pickle=False) as obs:
            state = np.stack((obs["q"], obs["v"]))
            if state.shape != (2, len(joints)) or not np.isfinite(state).all():
                raise ValueError(f"Invalid joint observation at frame {i}")
            states.append(state)
    return runtime, meta, spec, np.concatenate(commands), np.stack(states)


def _check_positions(station, meta):
    """An unchanged room recipe can still contain a revised task fixture."""
    if "pickup_position_m" in meta:
        name = station.bodies[0] if station.component and station.bodies else station.item
        pickup = next((p for p in station.places if p.name == name), None)
        if (
            pickup is None
            or meta.get("payload", name) != name
            or list(pickup.center) != meta["pickup_position_m"]
        ):
            raise ValueError("Recorded pickup position differs from the kitchen reset")
    if "destination_position_m" in meta:
        landing = getattr(station, "landing", None)
        if landing is None and getattr(station, "receiver", None) is not None:
            landing = station.receiver.center
        if landing is None or list(landing) != meta["destination_position_m"]:
            raise ValueError("Recorded destination position differs from the kitchen reset")


def verify_pairs(path):
    """Re-simulate native efforts without using the teacher or changing the archive."""
    try:
        with ZipFile(path) as archive:
            runtime, meta, spec, commands, states = _read(archive)
    except (BadZipFile, EOFError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid kitchen VLA episode: {exc}") from exc
    recorded = meta["runtime"].get("roboscenario") or {}
    if not isinstance(recorded, dict):
        raise ValueError("Invalid recorded RoboScenario version")
    station = build_station(meta["seed"], **spec, recorded_revision=recorded.get("commit"))
    _check_positions(station, meta)
    if (
        "placed_produce" in meta
        and placed_produce(station.places, meta["design"]) != meta["placed_produce"]
    ):
        raise ValueError("The recorded produce placements differ from the kitchen reset")
    if placed_swaps(station.places, meta["design"]) != meta.get("placed_swaps", {}):
        raise ValueError("The recorded stock replacements differ from the kitchen reset")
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
    outcome = {**outcome, **step_metadata(outcome)}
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
