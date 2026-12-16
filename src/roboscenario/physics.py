"""Record and verify synchronized RoboPhysics task batches on CPU or CUDA."""

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robophysics.task_config import TaskConfig, host

FORMAT = "roboscenario.physics/2"


def _digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _controls(batch, steps, seed):
    """Matched rest and forward controls, then seeded piecewise constant trials."""
    shape = (steps, batch.size, len(batch.low))
    rng = np.random.default_rng(seed)
    blocks = rng.uniform(batch.low, batch.high, size=((steps + 4) // 5, *shape[1:]))
    actions = np.repeat(blocks, 5, axis=0)[:steps]
    actions[:, 0] = np.clip(0.0, batch.low, batch.high)
    if batch.size > 1:
        actions[:, 1] = np.clip(0.3 * np.array(batch.high), batch.low, batch.high)
    return actions


def _simulate(config, worlds, steps, seed, camera_lane, actions=None):
    if (
        type(worlds) is not int
        or worlds <= 0
        or type(steps) is not int
        or not 1 <= steps <= config.max_steps
    ):
        raise ValueError("Expected positive worlds and steps within the task horizon")
    if camera_lane is not None and (type(camera_lane) is not int or not 0 <= camera_lane < worlds):
        raise ValueError("Camera lane must be inside the batch")
    batch, spec = config.build(worlds, seed=seed)
    cameras = (
        []
        if camera_lane is None
        else [batch.camera(k, *config.camera_size) for k in config.cameras]
    )
    policy = "matched-controls" if actions is None else "supplied"
    if actions is None:
        actions = _controls(batch, steps, seed)
    if (
        not isinstance(actions, np.ndarray)
        or actions.shape != (steps, worlds, len(batch.low))
        or actions.dtype.kind not in "iuf"
        or not np.isfinite(actions).all()
        or (actions < batch.low).any()
        or (actions > batch.high).any()
    ):
        raise ValueError("Expected bounded real actions with shape (steps, worlds, controls)")
    actions = actions.astype(np.float64, copy=False)
    records = {"state": [], "reward": []}
    if batch.goal is not None:
        records["success"] = []

    def sample(state):
        records["state"].append(host(state))
        for i, camera in enumerate(cameras):
            frame = camera.render(lane=camera_lane)
            for key in ("rgb", "depth", "instance"):
                records.setdefault(f"camera_{i}_{key}", []).append(getattr(frame, key))

    sample(batch.observe())
    for action in actions:
        state, reward, success = batch.step(action)
        sample(state)
        records["reward"].append(host(reward))
        if success is not None:
            records["success"].append(host(success))
    arrays = {k: np.stack(values) for k, values in records.items()}
    arrays.update(action=actions, timestamp=np.arange(steps + 1) / config.control_hz)
    if not all(np.isfinite(x).all() for x in arrays.values()):
        raise ValueError("Nonfinite simulation output")
    metadata = {
        "format": FORMAT,
        "seed": seed,
        "steps": steps,
        "worlds": worlds,
        "camera_lane": camera_lane,
        "policy": policy,
        "environment": spec,
        "instances": [c.instances for c in cameras],
        "final_successes": None if batch.goal is None else int(arrays["success"][-1].sum()),
    }
    return json.loads(json.dumps(metadata, allow_nan=False)), arrays


def collect(path, config, *, worlds=8, steps=None, seed=42, camera_lane=0, actions=None):
    """Create a new recording directory, writing the completion manifest last."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a fresh recording directory: {path}")
    if not isinstance(config, TaskConfig):
        # Also accept exported JSON and existing workbench TaskConfig callers.
        config = TaskConfig.from_dict(config if isinstance(config, dict) else config.to_dict())
    if steps is None:
        steps = config.max_steps
    info, arrays = _simulate(config, worlds, steps, seed, camera_lane, actions)
    path.mkdir(parents=True, exist_ok=False)
    data = path / "trajectory.npz"
    with data.open("xb") as stream:
        np.savez_compressed(stream, **arrays)
    info["sha256"] = _digest(data)
    (path / "manifest.json").write_text(
        json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return info


def replay(path):
    """Repeat dynamics with the original device, seed, lane count and sensor streams."""
    path = Path(path)
    info = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    data = path / "trajectory.npz"
    if info.get("format") == "roboscenario.physics/1":
        # The original collector delegated the same task description to the workbench.
        if (
            info.pop("robogogogo", None) != "0.27.0"
            or info["environment"]["backend_version"] != "0.2.0"
        ):
            raise ValueError("Unsupported legacy recording versions")
        info["format"] = FORMAT
        info["environment"]["backend_version"] = "0.2.1"
    if info.get("format") != FORMAT or info.pop("sha256", None) != _digest(data):
        raise ValueError("Unsupported batch format or trajectory hash mismatch")
    config = TaskConfig.from_dict(info["environment"]["config"])
    with np.load(data, allow_pickle=False) as stored:
        actual, arrays = _simulate(
            config,
            info["worlds"],
            info["steps"],
            info["seed"],
            info["camera_lane"],
            stored["action"] if info["policy"] == "supplied" else None,
        )
        if info != actual or sorted(stored.files) != sorted(arrays):
            raise ValueError("Replay contract, fields or outcomes changed")
        for key, array in arrays.items():
            expected = stored[key]
            if expected.dtype != array.dtype or not np.array_equal(array, expected):
                raise ValueError(f"Replay mismatch in {key}")
    return actual


def main(argv=None):
    from robophysics.tasks import EXAMPLES, example

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("collect")
    run.add_argument("path", type=Path)
    inputs = run.add_mutually_exclusive_group()
    inputs.add_argument("--config", type=Path, help="RoboGoGoGo task JSON")
    inputs.add_argument("--example", choices=EXAMPLES, default="push")
    run.add_argument("--worlds", type=int, default=8)
    run.add_argument("--steps", type=int)
    run.add_argument(
        "--actions", type=Path, help="Batch .npy or viewer actions.json for --worlds 1"
    )
    run.add_argument("--device", choices=["cpu", "cuda"])
    run.add_argument("--seed", type=int, default=42)
    images = run.add_mutually_exclusive_group()
    images.add_argument("--camera-lane", type=int, default=0)
    images.add_argument("--no-images", action="store_true")
    commands.add_parser("replay").add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "replay":
            info = replay(args.path)
        else:
            config = TaskConfig.from_dict(
                json.loads(args.config.read_text(encoding="utf-8"))
                if args.config
                else example(args.example)
            )
            if args.device:
                config = replace(config, kwargs={**config.kwargs, "device": args.device})
            actions = None
            if args.actions is not None:
                if args.actions.suffix.lower() == ".json":
                    single = np.asarray(json.loads(args.actions.read_text(encoding="utf-8")))
                    if args.worlds != 1 or single.ndim != 2:
                        raise ValueError(
                            "Viewer actions need --worlds 1 and a list of control vectors"
                        )
                    actions = single[:, None, :]
                    if args.steps is None:
                        args.steps = len(actions)
                else:
                    actions = np.load(args.actions, allow_pickle=False)
            info = collect(
                args.path,
                config,
                worlds=args.worlds,
                steps=args.steps,
                seed=args.seed,
                camera_lane=None if args.no_images else args.camera_lane,
                actions=actions,
            )
    except ImportError as exc:
        parser.error(f"Check the installation and use the physics-cuda extra for CUDA. {exc}")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, FloatingPointError) as exc:
        parser.error(str(exc))
    result = {key: info[key] for key in ("steps", "worlds", "camera_lane", "final_successes")}
    result.update(
        device=info["environment"]["task_metadata"]["device"], verified=args.command == "replay"
    )
    print(json.dumps(result))
    return 0
