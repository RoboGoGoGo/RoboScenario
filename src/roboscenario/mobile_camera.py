"""Render synchronized camera observations from a verified tray experiment."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from .mobile_trials import _lanes, replay
from .room_rgbd_capture import validate_calibration

WIDTH, HEIGHT = 320, 200
VIEWS = ("room", "tray")


def _cameras(lane, delta):
    import robographics as rg

    rotation = lane.robot.root[:3, :3]
    middle = lane.robot.center + rotation @ (0, lane.distance_m / 2, 0.55)
    tray = lane.robot.interaction_points()["upper_tray"] + delta
    return (
        rg.Camera(middle + rotation @ (2.42, -3.24, 1.65), middle, fovy=43),
        rg.Camera(tray + rotation @ (0.345, -0.388, 0.395), tray, fovy=40),
    )


def _calibration(camera):
    forward = np.subtract(camera.target, camera.eye, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, camera.up)
    right /= np.linalg.norm(right)
    pose = np.eye(4)
    pose[:3, :3] = np.column_stack((right, np.cross(forward, right), forward))
    pose[:3, 3] = camera.eye
    f = 0.5 * HEIGHT / np.tan(np.deg2rad(camera.fovy / 2))
    cal = {
        "width": WIDTH,
        "height": HEIGHT,
        "K": [[f, 0, (WIDTH - 1) / 2], [0, f, (HEIGHT - 1) / 2], [0, 0, 1]],
        "camera_to_world_cv": pose.tolist(),
        "near_clip_m": camera.near,
        "far_clip_m": camera.far,
    }
    validate_calibration(cal)
    return cal


def _pose(world, lane, attempt, tick):
    # The room stays at its imported start. Camera poses and rigid-body COM
    # positions need the same translation out of the moving simulation frame.
    state = world.observe()
    delta = np.subtract(attempt["centers_m"][tick], lane.robot.center)
    state[world.key(lane.robot.name + ".body", "position")] += delta
    for name, item in attempt["payload"]["items"].items():
        state[world.key(name + ".body", "position")] = item["position_m"][tick] + delta
        state[world.key(name + ".body", "rotation")] = np.array(item["rotation"][tick])
    return state, delta


def _save(path, **arrays):
    with path.open("xb") as stream:
        np.savez_compressed(stream, **arrays)
    return sha256(path.read_bytes()).hexdigest()


def capture(path, output, *, archive=None):
    """Write 10 Hz RGB-D, previous controls and separate evaluator data. Include the last tick."""
    import robographics as rg

    path, output = Path(path), Path(output)
    if output.exists():
        raise FileExistsError(f"Choose a fresh capture directory: {output}")
    report = replay(path, archive=archive)
    if "tray_hz" not in report:
        raise ValueError("Record a loaded trial with --tray-hz before rendering")
    data = (path / "attempts.json").read_bytes()
    if sha256(data).hexdigest() != report["attempts_sha256"]:
        raise ValueError("Recording changed after replay")
    lanes = {
        (lane.room.name, lane.robot.name): lane
        for lane in _lanes(report["room"], report["robot"], archive)
        if lane.cargo
    }
    renderer = rg.Renderer(WIDTH, HEIGHT, shadow_size=1536)
    output.mkdir(parents=True)
    trials = []
    current = None
    for i, attempt in enumerate(json.loads(data)["attempts"]):
        lane = lanes[attempt["room"], attempt["robot"]]
        if lane is not current:
            current = lane
            world = lane.room.world()
            view = lane.room.visuals(
                label_resolution=0, light=rg.Light((-0.34, -0.45, 1), (0, 0, 0.65), 4.6, 5)
            )
        for folder in ("observations", "evaluation"):
            (output / folder / f"{i:03}").mkdir(parents=True)
        frames = []
        previous = 0
        actions = np.asarray(attempt["wheel_radians"])
        hz = report["tray_hz"]
        for tick in [*range(0, len(actions), hz // 10), len(actions)]:
            state, delta = _pose(world, lane, attempt, tick)
            view.update(world, state)
            cameras = _cameras(lane, delta)
            frame = renderer.render_batch(view.scene, cameras)
            depth = np.where(frame.depth > 0, frame.depth, np.nan)
            name = f"{i:03}/{tick:05}.npz"
            observation = _save(
                output / "observations" / name,
                rgb=frame.rgb,
                depth_m=depth,
                previous_wheel_radians=actions[previous:tick],
            )
            evaluation = _save(output / "evaluation" / name, instance=frame.instance)
            frames.append(
                {
                    "file": name,
                    "tick": tick,
                    "time_s": tick / hz,
                    "calibration": [_calibration(camera) for camera in cameras],
                    "observation_sha256": observation,
                    "evaluation_sha256": evaluation,
                }
            )
            previous = tick
        trials.append(
            {
                "attempt": i,
                "instruction": attempt["instruction"],
                "instances": view.labels,
                "frames": frames,
            }
        )
    meta = {
        "format": "roboscenario.mobile_camera/1",
        "attempts_sha256": report["attempts_sha256"],
        "control_hz": report["tray_hz"],
        "views": VIEWS,
        "trials": trials,
    }
    (output / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return {"trials": len(trials), "views": VIEWS, "samples": sum(len(t["frames"]) for t in trials)}
