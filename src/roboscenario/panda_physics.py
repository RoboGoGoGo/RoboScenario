"""Collect and replay goal-matched Panda manipulation episodes on RoboPhysics."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

GOALS = {
    "blue": "Place the package on the blue target.",
    "orange": "Place the package on the orange target.",
    "still": "Keep still.",
}
SCHEMA = "roboscenario.panda-transfer.v1"
STEPS = 92
OBS = ("time", "q", "v", "tcp", "forces", "object", "rotation", "velocity", "angular_momentum")


def layout(seed, *, revision=2):
    rng = np.random.default_rng(seed)
    side = 1 if revision == 1 or seed % 2 == 0 else -1
    return {
        "xy": [rng.uniform(0.285, 0.345), rng.uniform(-0.018, 0.018)],
        "mass": rng.uniform(0.09, 0.18),
        "friction": rng.uniform(0.45, 0.85),
        "half_extents": [0.016, rng.uniform(0.017, 0.022), 0.025],
        "targets": {
            name: [rng.uniform(0.29, 0.34), sign * rng.uniform(0.085, 0.115)]
            for name, sign in (("blue", -side), ("orange", side))
        },
    }


def plan(seed, train, test, *, revision=2):
    if seed < 0 or min(train, test) < 1:
        raise ValueError("Choose a nonnegative seed and positive split sizes")
    cases = []
    for i in range(train + test):
        cases.append(
            {
                "id": f"layout-{seed + i}",
                "seed": seed + i,
                "split": "train" if i < train else "test",
                "layout": layout(seed + i, revision=revision),
            }
        )
    return cases


def reset(env, scene):
    return env.reset(**{key: scene[key] for key in ("xy", "mass", "friction", "half_extents")})


class Camera:
    """MuJoCo supplies only the mesh renderer. No dynamics calls are made here."""

    def __init__(self, env, size, *, revision=2):
        import mujoco as mj
        from robophysics.panda import panda_xml

        self.mj = mj
        root = panda_xml(env.assets, visual=True)
        world = root.find("worldbody")
        if revision >= 2:
            # Remove the simulator's end-effector axis and tracking markers.
            for body in world.iter("body"):
                for site in body.findall("site"):
                    body.remove(site)
            ET.SubElement(
                world, "geom", type="plane", pos="0 0 0", size="0 0 .05", rgba=".15 .19 .23 1"
            )
        ET.SubElement(root, "visual")
        ET.SubElement(root.find("visual"), "quality", offsamples="1", shadowsize="512")
        ET.SubElement(
            world,
            "light",
            pos=".5 -.15 1.5",
            dir="0 0 -1",
            directional="true",
            diffuse=".72 .72 .72",
            castshadow="false",
        )
        ET.SubElement(
            world, "camera", name="overhead", pos=".70 0 .91", xyaxes="0 1 0 -.82 0 .57", fovy="42"
        )
        ET.SubElement(
            world,
            "geom",
            type="box",
            size=".25 .32 .025",
            pos=f".35 0 {env.floor - 0.025}",
            rgba=".46 .49 .52 1",
        )
        for name, color in (("blue", ".08 .4 .95 1"), ("orange", "1 .42 .05 1")):
            marker = ET.SubElement(world, "body", mocap="true", name=name)
            ET.SubElement(marker, "geom", type="box", size=".035 .035 .0002", rgba=color)
        package = ET.SubElement(world, "body", mocap="true", name="package")
        ET.SubElement(
            package, "geom", type="box", name="cargo", size=".016 .022 .025", rgba=".86 .24 .32 1"
        )
        self.model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        self.data = mj.MjData(self.model)
        self.renderer = mj.Renderer(self.model, height=size, width=size)
        self.floor = env.floor

    def configure(self, scene):
        for i, key in enumerate(("blue", "orange")):
            self.data.mocap_pos[i] = [*scene["targets"][key], self.floor]
        self.model.geom("cargo").size[:] = scene["half_extents"]

    def frame(self, obs):
        self.data.qpos[:] = obs["q"]
        self.data.mocap_pos[2] = obs["object"]
        self.mj.mju_mat2Quat(self.data.mocap_quat[2], obs["rotation"].ravel())
        self.mj.mj_forward(self.model, self.data)
        self.renderer.update_scene(self.data, camera="overhead")
        return self.renderer.render().copy()

    def close(self):
        self.renderer.close()


def teacher(scene, goal, obs, floor, *, grip=12.0):
    """Privileged task-space teacher. Only commands the robot actuators."""
    if goal == "still":
        return np.tile(np.r_[obs["tcp"], 0.0], (STEPS, 1))
    x, y = scene["xy"]
    a, b = scene["targets"][goal]
    z = floor + scene["half_extents"][2]
    commands = [
        (16, [x, y, z, -6.0]),
        (10, [x, y, z, grip]),
        (12, [x, y, z + 0.08, grip]),
        (17, [a, b, z + 0.08, grip]),
        (12, [a, b, z + 0.001, grip]),
        (11, [a, b, z + 0.001, -7.0]),
        (14, [a, b, z + 0.085, -7.0]),
    ]
    return np.repeat([row for _, row in commands], [n for n, _ in commands], axis=0)


def measure(arrays, scene, goal, floor):
    """Score an observed trajectory without consulting actions or teacher phases."""
    pos, forces = arrays["object"], arrays["forces"]
    lift = pos[:, 2] - pos[0, 2]
    motion = np.linalg.norm(pos - pos[0], axis=1)
    robot_motion = abs(arrays["q"] - arrays["q"][0]).max()
    base = {
        "peak_lift_m": float(lift.max()),
        "object_motion_m": float(motion.max()),
        "max_joint_change": float(robot_motion),
        "pad_table_N": float(forces[:, 3].max()),
    }
    if goal == "still":
        return {**base, "success": bool(motion.max() < 0.001 and robot_motion < 0.001)}
    dist = np.linalg.norm(pos[-6:, :2] - scene["targets"][goal], axis=1)
    supported = (forces[:, :2].min(axis=1) > 0.1) & (lift > 0.045) & (forces[:, 2] < 0.05)
    resting = (
        np.max(abs(pos[-6:, 2] - floor - scene["half_extents"][2])) < 0.002
        and np.linalg.norm(arrays["velocity"][-6:], axis=1).max() < 0.005
        and forces[-6:, 2].min() > 0.1
        and forces[-6:, :2].max() < 0.05
        and np.min(arrays["tcp"][-6:, 2] - pos[-6:, 2]) > 0.04
    )
    return {
        **base,
        "target_error_m": float(dist.max()),
        "settled": bool(resting),
        "supported_frames": int(supported.sum()),
        "success": bool(
            resting
            and supported.sum() >= 4
            and dist.max() < 0.012
            and forces[:, 3].max() < 0.05
            and lift.min() > -0.002
        ),
    }


def execute(env, camera, actions):
    if np.shape(actions) != (STEPS, 4) or not np.isfinite(actions).all():
        raise ValueError("Expected a finite control sequence")
    history = [env.observe()]
    images = [camera.frame(history[0])] if camera else []
    efforts = []
    for a in actions:
        obs, trace = env.advance(a)
        history.append(obs)
        efforts.append(trace)
        if camera:
            images.append(camera.frame(obs))
    out = {k: np.stack([obs[k] for obs in history]) for k in OBS}
    out.update(action=np.asarray(actions), effort=np.stack(efforts))
    if images:
        out["rgb"] = np.stack(images)
    return out


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def start_hash(arrays):
    return hashlib.sha256(b"".join(arrays[k][0].tobytes() for k in (*OBS, "rgb"))).hexdigest()


def atomic_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    os.replace(tmp, path)


def collect(path, cases, size, *, resume=False):
    from robophysics.panda import Panda

    path.mkdir(parents=True, exist_ok=True)
    manifest = path / "manifest.json"
    config = {
        "schema": SCHEMA,
        "scene_revision": 2,
        "cases": cases,
        "size": size,
        "goals": GOALS,
        "steps": STEPS,
        "floor": 0.36,
        "dt": 0.002,
        "substeps": 20,
        "iterations": 24,
        "teacher_inputs": ["object start", "target positions", "package geometry"],
        "policy_inputs": ["rgb", "q", "v", "tcp", "instruction"],
    }
    records = {}
    if manifest.exists():
        previous = json.loads(manifest.read_text())
        if not resume or previous["config"] != config:
            raise ValueError("Existing collection requires --resume and identical settings")
        records = previous["episodes"]
    elif any(path.iterdir()):
        raise ValueError("Refusing to mix files into a nonempty directory")
    atomic_json(manifest, {"config": config, "episodes": records})
    env = Panda()
    camera = Camera(env, size)
    try:
        for case in cases:
            scene = case["layout"]
            reset(env, scene)
            initial = env.snapshot()
            camera.configure(scene)
            for goal in (*GOALS, "weak"):
                label = "blue" if goal == "weak" else goal
                key = case["id"] + "-" + goal
                target = path / (key + ".npz")
                old = records.get(key)
                if (
                    old
                    and old["status"] != "error"
                    and target.is_file()
                    and digest(target) == old["sha256"]
                ):
                    continue
                entry = {
                    "case": case["id"],
                    "goal": label,
                    "instruction": GOALS[label],
                    "control": goal == "weak",
                    "split": case["split"],
                }
                try:
                    obs = env.restore(initial)
                    actions = teacher(
                        scene, label, obs, env.floor, grip=0.5 if goal == "weak" else 12.0
                    )
                    data = execute(env, camera, actions)
                    result = measure(data, scene, label, env.floor)
                    with target.with_suffix(".tmp").open("wb") as f:
                        np.savez_compressed(f, **data)
                    os.replace(target.with_suffix(".tmp"), target)
                    entry.update(
                        status="success" if result["success"] else "failure",
                        measurements=result,
                        sha256=digest(target),
                        start=start_hash(data),
                    )
                except Exception as exc:
                    entry.update(status="error", error=f"{type(exc).__name__}: {exc}")
                records[key] = entry
                atomic_json(manifest, {"config": config, "episodes": records})
                print(key, entry["status"], entry.get("error", ""), flush=True)
    finally:
        camera.close()


def audit(path, *, replay=False):
    manifest = json.loads((path / "manifest.json").read_text())
    cfg, records = manifest["config"], manifest["episodes"]
    if (
        cfg["schema"] != SCHEMA
        or cfg["goals"] != GOALS
        or cfg["steps"] != STEPS
        or cfg["dt"] != 0.002
        or cfg["substeps"] != 20
        or cfg["iterations"] != 24
        or cfg["floor"] != 0.36
    ):
        raise ValueError("Unsupported episode contract")
    cases = cfg["cases"]
    if not cases or {c["split"] for c in cases} != {"train", "test"}:
        raise ValueError("Missing split")
    count = sum(c["split"] == "train" for c in cases)
    revision = cfg.get("scene_revision", 1)
    if revision not in (1, 2) or cases != plan(
        cases[0]["seed"], count, len(cases) - count, revision=revision
    ):
        raise ValueError("Case schedule or physical split changed")
    if replay:
        from robophysics.panda import Panda

        env = Panda()
    counts = {"success": 0, "failure": 0, "error": 0}
    expected = set()
    starts = set()
    for case in cfg["cases"]:
        scene = case["layout"]
        group = set()
        for name in (*GOALS, "weak"):
            key = f"{case['id']}-{name}"
            expected.add(key)
            meta = records[key]
            label = "blue" if name == "weak" else name
            if (
                meta["goal"] != label
                or meta["split"] != case["split"]
                or meta["case"] != case["id"]
                or meta["control"] != (name == "weak")
                or meta["instruction"] != GOALS[label]
            ):
                raise ValueError(f"{key} inconsistent episode identity")
            counts[meta["status"]] += 1
            if meta["status"] == "error":
                continue
            file = path / (key + ".npz")
            if digest(file) != meta["sha256"]:
                raise ValueError(f"{key} file digest differs")
            with np.load(file, allow_pickle=False) as f:
                data = dict(f)
            shapes = {
                "time": (),
                "q": (9,),
                "v": (9,),
                "tcp": (3,),
                "forces": (4,),
                "object": (3,),
                "rotation": (3, 3),
                "velocity": (3,),
                "angular_momentum": (3,),
            }
            if (
                any(data[k].shape != (STEPS + 1, *shape) for k, shape in shapes.items())
                or data["rgb"].shape != (STEPS + 1, cfg["size"], cfg["size"], 3)
                or data["rgb"].dtype != np.uint8
                or data["rgb"].std() < 2.0
                or data["action"].shape != (STEPS, 4)
                or data["effort"].shape != (STEPS, cfg["substeps"], 9)
                or any(not np.isfinite(a).all() for a in data.values())
                or not np.allclose(data["time"], np.arange(STEPS + 1) * cfg["dt"] * cfg["substeps"])
            ):
                raise ValueError(f"{key} invalid trace")
            if not np.allclose(
                data["object"][0], [*scene["xy"], cfg["floor"] + scene["half_extents"][2]]
            ):
                raise ValueError(f"{key} object start does not match schedule")
            if (
                label != "still"
                and meta["status"] == "success"
                and np.array_equal(data["rgb"][0], data["rgb"][-1])
            ):
                raise ValueError(f"{key} stale image stream")
            h = start_hash(data)
            group.add(h)
            result = measure(data, scene, label, cfg["floor"])
            if (
                h != meta["start"]
                or result != meta["measurements"]
                or result["success"] != (meta["status"] == "success")
            ):
                raise ValueError(f"{key} mismatched initial state or verdict")
            if name == "weak" and result["success"]:
                raise ValueError(f"{key} negative control unexpectedly succeeded")
            if replay:
                reset(env, scene)
                observed = execute(env, None, data["action"])
                for field, value in observed.items():
                    np.testing.assert_allclose(
                        value, data[field], atol=1e-8, rtol=1e-7, err_msg=f"{key} {field}"
                    )
        if len(group) != 1 or starts.intersection(group):
            raise ValueError("Expected a distinct matched start per layout")
        starts.update(group)
    if expected != set(records) or counts["error"] or len(starts) != len(cfg["cases"]):
        raise ValueError(f"Incomplete batch {counts}")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("collect", "audit"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--train", type=int, default=6)
    parser.add_argument("--test", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--size", type=int, default=128, choices=(96, 128, 160, 224))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "collect":
        collect(args.path, plan(args.seed, args.train, args.test), args.size, resume=args.resume)
    print(json.dumps(audit(args.path, replay=args.replay)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
