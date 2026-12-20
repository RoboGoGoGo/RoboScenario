"""Recover native motion for existing captures without replacing their observations."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from robophysics.camera import camera_ticks

from .room_rgbd_capture import local_file, sha256
from .sensor_capture import FORMAT, LEGACY, Rig, _store
from .sensor_demo import motion_metadata, trajectory
from .sensor_sources import recordings


def _check_trial(root, index, trial, config, source, row, actions, outcome):
    ticks = camera_ticks(len(actions), source.hz, config["rate"])
    if (
        trial["robot"] != source.base.asset.name
        or trial["instance"] != source.base.name
        or trial["instruction"] != row["instruction"]
        or trial["controller"] != row["controller"]
        or trial["action"] != source.action
        or trial["control_hz"] != source.hz
        or trial["outcome"] != outcome
        or ticks != [f["tick"] for f in trial["frames"]]
    ):
        raise ValueError(f"Trial {index} does not match its source")
    previous = 0
    for f in trial["frames"]:
        tick = f["tick"]
        name = f"{index:03}/{tick:06}.npz"
        if f["file"] != name or f["time_s"] != tick / source.hz:
            raise ValueError("Invalid frame or timestamp")
        obs = local_file(root, "observations/" + name)
        if (
            sha256(obs) != f["observation_sha256"]
            or sha256(local_file(root, "evaluation/" + name)) != f["evaluation_sha256"]
        ):
            raise ValueError("Changed policy or evaluation data")
        with np.load(obs, allow_pickle=False) as stored:
            if not np.array_equal(stored["previous_action"], actions[previous:tick]):
                raise ValueError("Recorded controls differ from source")
        previous = tick


def prepare(source, output, *, archive=None):
    """Verify inputs once. Publish a separate motion index bound to this exact manifest."""
    root = Path(output).resolve()
    path = local_file(root, "manifest.json")
    digest = sha256(path)
    doc = json.loads(path.read_bytes())
    config = doc["config"]
    original = local_file(source, "manifest.json")

    def check_inputs():
        if (
            doc["format"] not in (FORMAT, LEGACY)
            or sha256(path) != digest
            or sha256(original) != doc["source_sha256"]
            or (sha256(archive) if archive else None) != doc["archive_sha256"]
        ):
            raise ValueError("Capture, source or layout digest mismatch")

    check_inputs()
    target = root / "motion"
    if target.exists() or target.is_symlink():
        raise ValueError("Motion directory already exists")
    entries = {}
    with TemporaryDirectory(dir=root, prefix=".motion-") as temp:
        traces = recordings(source, archive, config["control_hz"])
        rig = None
        for i, (trial, trace) in enumerate(zip(doc["trials"], traces, strict=True)):
            s, row, actions, outcome = trace
            _check_trial(root, i, trial, config, s, row, actions, outcome)
            if "trajectory_sha256" in trial:
                continue
            if rig is None or rig.source is not s:
                rig = Rig(s, config, doc["format"] == LEGACY)
            if trial.get("start_group", rig.scene.group) != rig.scene.group:
                raise ValueError("Scene differs from capture")
            data = trajectory(rig, len(actions))
            meta = motion_metadata(rig)
            if trial.get("instances", meta["instances"]) != meta["instances"]:
                raise ValueError("Instance labels differ from capture")
            names = json.loads(data["layout"].tobytes())["cameras"]
            for f in trial["frames"]:
                cameras = {
                    k: v["calibration"] for k, v in f["sensors"].items() if "calibration" in v
                }
                if cameras.keys() != rig.views.keys():
                    raise ValueError("Camera selection differs from capture")
                for name, cal in cameras.items():
                    pose = data["cameras"][f["tick"], names.index(name)]
                    # Different BLAS builds can change the last bit of a matrix product.
                    # Require numerical agreement, then keep the original pose verbatim.
                    recorded = np.asarray(cal["camera_to_world_cv"])
                    if recorded.shape != pose.shape or not np.allclose(
                        pose, recorded, rtol=0, atol=1e-12
                    ):
                        raise ValueError("Camera pose differs from capture")
                    pose[:] = recorded
            meta["trajectory_sha256"] = _store(Path(temp), "trajectory", f"{i:03}.npz", data, False)
            entries[i] = meta
        if not entries:
            raise ValueError("All trials already include motion")
        check_inputs()
        (Path(temp) / "manifest.json").write_text(
            json.dumps(
                dict(format="roboscenario.motion/1", capture_sha256=digest, trials=entries),
                allow_nan=False,
            )
        )
        Path(temp).rename(target)
    return dict(path=str(target), trials=len(entries))
