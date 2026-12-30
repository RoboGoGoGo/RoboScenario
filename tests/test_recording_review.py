"""Reject a partial copy even when the replay summary still says it passed."""

import hashlib
import json

import pytest

from roboscenario.kitchen.recording_review import check_recording
from roboscenario.kitchen.review import VIEWS
from roboscenario.lerobot_export import CAMERAS


def package(folder, *, bad_pose=False, missing_final=False):
    def write(name, data=None):
        path = folder / name
        path.parent.mkdir(exist_ok=True, parents=True)
        raw = json.dumps(data if data is not None else name).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    policy = []
    hd = []
    for tick in (0, 25):
        name = f"000/{tick:06}.npz"
        policy.append(
            dict(
                tick=tick,
                file=name,
                observation_sha256=write("observations/" + name),
                evaluation_sha256=write("evaluation/" + name),
                sensors={key: dict(calibration=dict(camera_to_world_cv=[tick])) for key in CAMERAS},
            )
        )
        if missing_final and tick:
            continue
        poses = {key: [tick] for key in VIEWS}
        if bad_pose and tick:
            poses["wrist"] = [0]
        hd.append(
            dict(
                tick=tick,
                poses=poses,
                sha256=[write(f"demo/kitchen/000/{tick:06}-{i}.jpg") for i in range(4)],
            )
        )
    trial = dict(control_hz=250, trajectory_sha256=write("trajectory/000.npz"), frames=policy)
    capture = write(
        "manifest.json", dict(source_sha256=write("source/manifest.json"), trials=[trial])
    )
    recording = dict(cameras={key: dict(width=1920, height=1080) for key in VIEWS}, frames=hd)
    demo = write(
        "demo/kitchen/manifest.json",
        dict(rate=10, encoding="jpg", capture_sha256=capture, trials={"0": recording}),
    )
    videos = {key: write(f"demo/kitchen/video/{key}.mp4") for key in VIEWS}
    write("demo/kitchen/video/index.json", dict(demo_sha256=demo, videos=videos))
    return dict(replay_sha256=write("replay.json"), capture_sha256=capture, steps=25)


@pytest.mark.parametrize(
    "name",
    [
        "replay.json",
        "source/manifest.json",
        "trajectory/000.npz",
        "observations/000/000025.npz",
        "evaluation/000/000000.npz",
        "demo/kitchen/video/wrist.mp4",
        "demo/kitchen/000/000025-0.jpg",
    ],
)
def test_incomplete_copy(tmp_path, name):
    row = package(tmp_path)
    check_recording(tmp_path, row)
    (tmp_path / name).write_bytes(b"")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        check_recording(tmp_path, row)


def test_hd_pose_matches_recorded_camera(tmp_path):
    row = package(tmp_path, bad_pose=True)
    with pytest.raises(ValueError, match="wrist pose"):
        check_recording(tmp_path, row)


def test_require_terminal_observation(tmp_path):
    row = package(tmp_path, missing_final=True)
    with pytest.raises(ValueError):
        check_recording(tmp_path, row)
