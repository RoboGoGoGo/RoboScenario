"""Collect matched transfers from an imported arm or replay recorded joint efforts."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile

import numpy as np

FORMAT = "roboscenario.scara/1"


def _plan(goal, grip_n, supplied):
    from .scara import GOALS

    if type(supplied) is not bool:
        raise ValueError("Invalid effort source")
    if goal is None:
        if grip_n is not None or supplied:
            raise ValueError("Choose --goal with custom actuation")
        return [(g, 3.0) for g in GOALS] + [("left-left", 0.05)]
    if goal not in GOALS or (supplied and grip_n is not None):
        raise ValueError("Choose a SCARA goal and one control source")
    if supplied:
        return [(goal, None)]
    return [(goal, 3.0 if grip_n is None else grip_n)]


def _setup(bench):
    from .scara import DT, SIDES, STEPS

    return {
        "format": FORMAT,
        "initial": bench.initial,
        "joints": list(bench.arm.physics.joint_names),
        "dt_s": DT,
        "steps": STEPS,
        "objects": list(SIDES),
        "targets_m": bench.targets,
        "robot": bench.arm.rig.asset.name,
        "urdf_sha256": sha256(bench.arm.rig.urdf()).hexdigest(),
        "contact_model": "four_spheres_per_pad",
    }


def _result(index, goal, grip, outcome, digest):
    from .scara import GOALS

    return {
        "file": f"{index}.npz",
        "sha256": digest,
        "goal": goal,
        "instruction": GOALS[goal],
        "controller": "supplied" if grip is None else "privileged_joint_feedback",
        "jaw_limit_n": grip,
        "outcome": outcome,
    }


def collect(path, *, goal=None, grip_n=None, efforts=None):
    from .scara import RelayBench

    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a fresh recording directory: {path}")
    plan = _plan(goal, grip_n, efforts is not None)
    bench = RelayBench()
    results = []
    info = _setup(bench)
    for index, (command, grip) in enumerate(plan):
        outcome, data = bench.execute(command, grip_n=grip, efforts=efforts)
        if not index:
            path.mkdir(parents=True, exist_ok=False)
        file = path / f"{index}.npz"
        with file.open("xb") as stream:
            np.savez_compressed(stream, **data)
        results.append(
            _result(index, command, grip, outcome, sha256(file.read_bytes()).hexdigest())
        )
    info.update(goal=goal, grip_n=grip_n, supplied=efforts is not None, attempts=results)
    # Only a completely executed set gets a manifest. A failed grasp is a valid attempt.
    (path / "manifest.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    return info


def replay(path, *, probe_traces=None):
    """Check model, initial checkpoint, effort bounds, every state, contacts and outcome."""
    from .scara import RelayBench

    path = Path(path)
    saved = json.loads((path / "manifest.json").read_bytes())
    if not isinstance(saved, dict) or saved.get("format") != FORMAT:
        raise ValueError("Unknown SCARA recording format")
    try:
        plan = _plan(saved["goal"], saved["grip_n"], saved["supplied"])
        attempts = saved["attempts"]
        if not isinstance(attempts, list) or len(attempts) != len(plan):
            raise ValueError("Wrong number of SCARA attempts")
        bench = RelayBench()
        setup = _setup(bench)
        if any(saved[key] != value for key, value in setup.items()):
            raise ValueError("SCARA model, targets or initial state changed")
        for index, (goal, grip) in enumerate(plan):
            file = path / f"{index}.npz"
            digest = sha256(file.read_bytes()).hexdigest()
            if digest != attempts[index]["sha256"]:
                raise ValueError(f"Hash mismatch for {file.name}")
            with np.load(file, allow_pickle=False) as stored:
                callback = None
                if probe_traces is not None:
                    from robophysics.mounted_sensors import probe_loads

                    loads = np.zeros((setup["steps"] + 1, len(bench.contact_parts), 4))
                    probe_traces.append(loads)

                    def callback(tick, world, trace=loads):
                        trace[tick] = probe_loads(world)

                outcome, data = bench.execute(goal, efforts=stored["effort"], on_step=callback)
                if attempts[index] != _result(index, goal, grip, outcome, digest):
                    raise ValueError(f"Metadata or outcome changed for {file.name}")
                if grip is not None:
                    bench.check_script(goal, grip, data)
                if sorted(stored.files) != sorted(data):
                    raise ValueError(f"Unexpected state fields for {file.name}")
                for key, values in data.items():
                    original = stored[key]
                    if original.dtype != values.dtype or not np.array_equal(original, values):
                        raise ValueError(f"Replay mismatch in {file.name} field {key}")
    except (KeyError, TypeError, BadZipFile) as exc:
        raise ValueError("Invalid SCARA recording") from exc
    return saved


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario scara", description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    run = cmd.add_parser("collect", help="Record four transfers, a hold and a weak-grip attempt")
    run.add_argument("path", type=Path)
    run.add_argument("--goal", help="One of left-left, left-right, right-left, right-right, hold")
    controls = run.add_mutually_exclusive_group()
    controls.add_argument(
        "--grip-n", type=float, help="Reference controller closing effort per jaw"
    )
    controls.add_argument(
        "--efforts", type=Path, help="NumPy array of joint efforts, one row per step"
    )
    cmd.add_parser("replay", help="Replay the stored controls").add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            efforts = np.load(args.efforts, allow_pickle=False) if args.efforts else None
            info = collect(args.path, goal=args.goal, grip_n=args.grip_n, efforts=efforts)
        else:
            info = replay(args.path)
    except ImportError as exc:
        print(f"Install the arm tools with pip install '.[assets]'. {exc}", file=sys.stderr)
        return 2
    except (
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        RuntimeError,
        EOFError,
        BadZipFile,
    ) as exc:
        print(f"roboscenario scara: {exc}", file=sys.stderr)
        return 2
    passed = sum(r["outcome"]["passed"] for r in info["attempts"])
    print(
        json.dumps(
            dict(
                verified=args.command == "replay",
                passed=passed,
                failed=len(info["attempts"]) - passed,
                attempts=info["attempts"],
            ),
            indent=2,
        )
    )
    return 0
