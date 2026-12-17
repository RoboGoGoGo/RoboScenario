"""Collect or replay matched close, hold and overtravel trials on a cabinet drawer."""

import numpy as np

from .panda_physics import STEPS, Camera, camera_settings, digest, execute
from .panda_trials import arguments, collect, record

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


def setup(xml, case, hz, *, cabinet=False):
    """Build the same articulated drawer for collection and state-based camera replay."""
    from robophysics.fixture_xml import load_fixture
    from robophysics.panda import Panda
    from robophysics.rigid import PadCompliance

    f = load_fixture(xml, "top_level", origin=case["origin"], yaw=-np.pi / 2, q=case["q"])
    if f.pivot is not None or not np.allclose(f.axis, [1, 0, 0]):
        raise ValueError("Expected the cabinet top drawer sliding along local y")
    scene = None
    if cabinet:
        from robophysics.fixture_xml import load_fixed_body
        from robophysics.scene import StaticScene

        scene = StaticScene(load_fixed_body(xml, "base", origin=case["origin"], yaw=-np.pi / 2))
    env = Panda(
        scene=scene,
        fixtures=[f],
        dt=1 / hz,
        substeps=hz // 25,
        link_collisions=True,
        pad_compliance=PadCompliance(40000.0, 20.0, 0.002),
    )
    obs = env.reset(xy=(0.29, 0.17))
    camera = Camera(env, 96)
    camera.renderer.configure(None)
    return env, camera, obs


def _trial(job):
    xml, case, mode, hz, path, expected = job
    env, camera, obs = setup(xml, case, hz)
    trace = execute(env, camera, _commands(case, mode, obs["tcp"]))
    if not np.any(trace["instance"][0] == 200):
        raise ValueError("Missing drawer in initial image")
    return record(
        obs, trace, case, COMMANDS[mode], mode == "overtravel", score(trace, mode), path, expected
    )


def main(argv=None):
    args = arguments(__doc__, "xml", 11000, argv)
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
    status = collect(args, config, COMMANDS, args.xml, _trial)
    if digest(args.xml) != config["xml_sha256"]:
        raise ValueError("Drawer asset changed")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
