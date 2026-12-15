"""Collect and replay physical mug transfers from local LIBERO collision meshes."""

import numpy as np

from .panda_physics import STEPS, Camera, camera_settings, digest, execute
from .panda_trials import arguments, collect, record

MOVE = "Lift the mug, move it 9 cm along positive Y and set it down upright."
COMMANDS = {"rim": MOVE, "handle": MOVE, "weak": MOVE, "hold": "Keep still."}
# Teacher labels in the supplied collision mesh frames, in metres.
GRASPS = {
    "porcelain_mug": {"rim": (0.015, 0.043, 0.096), "handle": (-0.060, 0.0, 0.070)},
    "red_coffee_mug": {"rim": (-0.016, 0.038, 0.117), "handle": (0.055, 0.0, 0.100)},
    "white_yellow_mug": {"rim": (-0.018, 0.045, 0.092), "handle": (0.064, 0.0, 0.076)},
}


def plan(seed, train, test):
    if min(train, test) < 1 or seed < 0:
        raise ValueError("Expected positive splits and nonnegative seed")
    for index in range(train + test):
        for mug in GRASPS:
            rng = np.random.default_rng(seed)
            yield {
                "seed": seed,
                "split": "train" if index < train else "test",
                "mesh": mug,
                "xy": rng.uniform([0.307, -0.087], [0.333, -0.067]).tolist(),
                "mass": float(rng.uniform(0.20, 0.25)),
                "friction": float(rng.uniform(0.55, 0.75)),
            }
            seed += 1


def commands(point, tcp, mode):
    if mode == "hold":
        return np.tile(np.r_[tcp, 0.0], (STEPS, 1))
    grip = 0.5 if mode == "weak" else 16.0
    return np.array(
        [
            [point[0], point[1] + dy, point[2] + dz, g]
            for dy, dz, g, count in [
                (0, 0, -6.0, 16),
                (0, 0, grip, 10),
                (0, 0.075, grip, 16),
                (0.09, 0.075, grip, 15),
                (0.09, 0.001, grip, 15),
                (0.09, 0.001, -7.0, 10),
                (0.09, 0.075, -7.0, 10),
            ]
            for _ in range(count)
        ]
    )


def score(trace, mode):
    offset = trace["object"] - trace["object"][0]
    axis = trace["rotation"] @ trace["rotation"][0, 2]
    tilt = np.degrees(np.arccos(np.clip(axis[:, 2], -1.0, 1.0)))
    error = np.linalg.norm(offset[-1, :2] - [0.0, 0.09])
    forces = trace["forces"]
    released = forces[-5:, :2].max() < 0.1 and trace["tcp"][-1, 2] - trace["object"][-1, 2] > 0.07
    settled = (
        np.linalg.norm(trace["velocity"][-5:], axis=1).max() < 0.01 and abs(offset[-1, 2]) < 0.003
    )
    lifted = (
        offset[42:58, 2].min() > 0.045
        and forces[42:58, 2].max() < 0.1
        and forces[42:58, :2].min() > 1.0
    )
    still = (
        np.linalg.norm(offset, axis=1).max() < 0.001
        and tilt.max() < 1.0
        and abs(trace["q"] - trace["q"][0]).max() < 0.002
    )
    moved = (
        lifted and released and settled and error < 0.02 and tilt.max() < 20.0 and tilt[-1] < 5.0
    )
    return {
        "success": bool(still if mode == "hold" else moved),
        "lifted": bool(lifted),
        "released": bool(released),
        "settled": bool(settled),
        "max_lift_m": float(offset[:, 2].max()),
        "max_tilt_deg": float(tilt.max()),
        "placement_error_m": float(error),
        "max_mean_pad_load_N": float(forces[:, :2].max()),
    }


def setup(path, case, hz):
    from robophysics.mesh import TriangleMesh
    from robophysics.panda import HOME, Panda
    from robophysics.rigid import PadCompliance
    from robophysics.solid import Solid

    s = Solid(TriangleMesh.from_obj(path))
    env = Panda(
        dt=1 / hz,
        substeps=hz // 25,
        link_collisions=True,
        pad_compliance=PadCompliance(40000.0, 20.0, 0.002),
    )
    # Raise the wrist before approaching tall rims, retaining tool orientation.
    q = np.array(HOME)
    q[3] += 0.15
    q[5] -= 0.15
    obs = env.reset(xy=case["xy"], mass=case["mass"], friction=case["friction"], solid=s, q=q)
    camera = Camera(env, 96)
    camera.renderer.configure(None)
    return env, camera, obs


def _trial(job):
    assets, case, mode, hz, path, expected = job
    name = case["mesh"]
    env, camera, obs = setup(assets[name], case, hz)
    site = GRASPS[name]["handle" if mode == "handle" else "rim"]
    point = obs["object"] + site - env.payload.solid.center
    trace = execute(env, camera, commands(point, obs["tcp"], mode))
    if not np.any(trace["instance"][0] == 10):
        raise ValueError("Missing mug in initial image")
    return record(
        obs,
        trace,
        case,
        COMMANDS[mode],
        mode in ("weak", "handle"),
        score(trace, mode),
        path,
        expected,
    )


def main(argv=None):
    args = arguments(__doc__, "objects", 12000, argv)
    assets = {key: args.objects / key / (key + "_col.obj") for key in GRASPS}
    hashes = {key: digest(path) for key, path in assets.items()}
    config = {
        "schema": "roboscenario.panda-mug.v1",
        "cases": list(plan(args.seed, args.train, args.test)),
        "physics_hz": args.hz,
        "camera": camera_settings(96),
        "assets": hashes,
        "teacher_inputs": ["annotated grasp sites", "mesh frame", "initial tcp"],
        "learner_inputs": ["rgb", "q", "v", "tcp", "instruction"],
    }
    status = collect(args, config, COMMANDS, assets, _trial)
    if hashes != {key: digest(path) for key, path in assets.items()}:
        raise ValueError("Mug asset changed")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
