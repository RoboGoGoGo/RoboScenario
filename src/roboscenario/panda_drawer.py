"""Collect or replay matched close, hold and overtravel trials on a cabinet drawer."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .panda_physics import STEPS, Camera, atomic_json, camera_settings, digest, execute

COMMANDS = {
    "close": "Close the drawer and release it.",
    "hold": "Keep still.",
    "overtravel": "Close the drawer and release it.",
}


def _plan(seed, train, test):
    if min(train, test) < 1 or seed < 0:
        raise ValueError("Expected positive splits and nonnegative seed")
    for i in range(train + test):
        rng = np.random.default_rng(seed + i)
        yield {
            "seed": seed + i,
            "split": "train" if i < train else "test",
            "origin": [float(rng.uniform(0.52, 0.55)), float(rng.uniform(-0.008, 0.008)), 0.29],
            "q": float(rng.uniform(-0.085, -0.058)),
        }


def _commands(case, mode, tcp):
    # Privileged teacher commands a Cartesian push and release. No fixture effort.
    commands = np.tile(np.r_[tcp, 0.0], (STEPS, 1))
    if mode == "close":
        target = np.array([case["origin"][0] - 0.088, case["origin"][1], tcp[2]])
        commands[:30, :3] += np.minimum(1, np.arange(1, 31) / 28)[:, None] * (target - tcp)
    if mode == "overtravel":
        commands[:] = [0.44, 0, 0.474, 4]
    return commands


def score(trace, mode):
    q = trace["fixture_q"][:, 0]
    load = trace["link_loads"][:, :, 1].sum(axis=1)
    drift = np.linalg.norm(trace["object"] - trace["object"][0], axis=1).max()
    still = abs(trace["q"] - trace["q"][0]).max() < 0.001 and abs(q - q[0]).max() < 0.001
    released = (
        np.max(abs(trace["fixture_v"][-6:])) < 0.002
        and load[-6:].max() < 0.05
        and np.max(np.linalg.norm(trace["tcp"][-6:] - trace["tcp"][0], axis=1)) < 0.003
    )
    # The 25 N cutoff is a dataset selection criterion on 40 ms mean loads.
    closed = abs(q[-1]) < 0.006 and q[-1] - q[0] > 0.045 and 0.1 < load.max() < 25.0 and released
    valid = drift < 0.001 and not np.any(trace["fixture_effort"])
    return {
        "success": bool(valid and (still if mode == "hold" else closed)),
        "travel_m": float(q[-1] - q[0]),
        "final_q_m": float(q[-1]),
        "released": bool(released),
        "peak_mean_load_N": float(load.max()),
        "other_motion_m": float(drift),
    }


def _trial(job):
    from robophysics.fixture_xml import load_fixture
    from robophysics.panda import Panda
    from robophysics.rigid import PadCompliance

    xml, case, mode, hz, path, expected = job
    f = load_fixture(xml, "top_level", origin=case["origin"], yaw=-np.pi / 2, q=case["q"])
    if f.pivot is not None or not np.allclose(f.axis, [1, 0, 0]):
        raise ValueError("Expected the cabinet top drawer sliding along local y")
    env = Panda(
        fixtures=[f],
        dt=1 / hz,
        substeps=hz // 25,
        link_collisions=True,
        pad_compliance=PadCompliance(40000.0, 20.0, 0.002),
    )
    obs = env.reset(xy=(0.29, 0.17))
    camera = Camera(env, 96)
    camera.renderer.configure(None)
    trace = execute(env, camera, _commands(case, mode, obs["tcp"]))
    if not np.any(trace["instance"][0] == 200):
        raise ValueError("Missing drawer in initial image")
    start = hashlib.sha256()
    for key in sorted(obs.keys() | {"rgb", "depth", "instance"}):
        start.update(trace[key][0].tobytes())
    metrics = score(trace, mode)
    if expected is None:
        np.savez_compressed(path, **trace)
    else:
        if digest(path) != expected["sha256"]:
            raise ValueError("Archive checksum changed")
        with np.load(path, allow_pickle=False) as old:
            if set(old.files) != set(trace):
                raise ValueError("Channel set changed")
            for k, array in trace.items():
                np.testing.assert_array_equal(array, old[k], err_msg=k)
    return {
        "instruction": COMMANDS[mode],
        "split": case["split"],
        "start": start.hexdigest(),
        "control": mode == "overtravel",
        "metrics": metrics,
        "sha256": digest(path),
        "status": "success" if metrics["success"] else "failure",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=11000)
    parser.add_argument("--train", type=int, default=2)
    parser.add_argument("--test", type=int, default=2)
    parser.add_argument("--hz", type=int, choices=(500, 1000, 2000), default=500)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("Expected positive workers")
    cases = list(_plan(args.seed, args.train, args.test))
    config = {
        "schema": "roboscenario.panda-drawer.v1",
        "cases": cases,
        "physics_hz": args.hz,
        "camera": camera_settings(96),
        "xml_sha256": digest(args.xml),
        "teacher_inputs": ["fixture origin", "initial tcp"],
        "learner_inputs": ["rgb", "q", "v", "tcp", "instruction"],
    }
    path = args.output / "manifest.json"
    records = {}
    if args.verify:
        previous = json.loads(path.read_text())
        if previous["config"] != config:
            raise ValueError("Changed configuration or drawer asset")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        atomic_json(path, {"config": config, "episodes": records})
    starts = {}
    errors = 0
    with ProcessPoolExecutor(
        min(args.workers, len(cases) * 3), mp_context=get_context("spawn")
    ) as pool:
        pending = {}
        for case in cases:
            for mode in COMMANDS:
                name = f"{case['seed']}-{mode}"
                archive = args.output / (name + ".npz")
                expected = previous["episodes"][name] if args.verify else None
                pending[name] = pool.submit(
                    _trial, (args.xml, case, mode, args.hz, archive, expected)
                )
        for key, future in pending.items():
            try:
                row = future.result()
                layout = key.split("-")[0]
                if starts.setdefault(layout, row["start"]) != row["start"]:
                    raise ValueError("Mismatched initial conditions")
            except Exception as exc:
                if args.verify:
                    raise
                row = {"status": "error", "error": str(exc)}
                errors += 1
            records[key] = row
            if not args.verify:
                atomic_json(path, {"config": config, "episodes": records})
    if digest(args.xml) != config["xml_sha256"] or len(set(starts.values())) != len(cases):
        raise ValueError("Invalid drawer inputs or start groups")
    if args.verify and records != previous["episodes"]:
        raise ValueError("Trial outcome or schedule changed")
    print(
        json.dumps(
            {
                mode: sum(
                    row["status"] == "success"
                    for key, row in records.items()
                    if key.endswith("-" + mode)
                )
                for mode in COMMANDS
            }
            | {"layouts": len(cases), "errors": errors}
        )
    )
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
