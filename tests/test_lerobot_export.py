"""The training copy retains every control interval and camera, in order."""

import io
import json
from zipfile import ZipFile

import numpy as np
import pytest

from roboscenario import lerobot_export as lr


def _episode(path, uid, *, ticks=25, cameras=("onboard", "wrist")):
    pairs = []
    with ZipFile(path, "w") as archive:
        for i in range(3):
            frames = {}
            for cam, color in zip(cameras, [40, 180], strict=True):
                frames[cam + "_rgb"] = np.full((160, 224, 3), color + i * 10, np.uint8)
                depth = np.full((160, 224), i + 1, np.float32)
                depth[0, :3] = [np.nan, np.inf, 18.0]
                frames[cam + "_depth_m"] = depth
            obs = io.BytesIO()
            np.savez(obs, q=np.arange(12) + i, v=-np.arange(12), **frames)
            act = io.BytesIO()
            np.save(act, np.arange(300).reshape(25, 12) + 300 * i)
            pairs.append(
                dict(
                    observation=f"{i}.npz",
                    action=f"{i}.npy",
                    tick=i * ticks,
                    end_tick=(i + 1) * ticks,
                )
            )
            archive.writestr(f"{i}.npz", obs.getvalue())
            archive.writestr(f"{i}.npy", act.getvalue())
        meta = dict(
            format="roboscenario.vla-pairs/1",
            trial=uid,
            passed=True,
            robot="mobile_panda",
            action="joint_effort",
            control_hz=250,
            joints=[f"j{i}" for i in range(12)],
            instruction="Close " + uid,
            cameras=cameras,
            pairs=pairs,
            seed=7,
        )
        archive.writestr("manifest.json", json.dumps(meta))


def test_time_major_efforts_and_depth(tmp_path):
    _episode(tmp_path / "one.zip", "one")
    for episode in lr._archives(tmp_path):
        meta = json.loads(episode.read("manifest.json"))
        features = lr._features(lr._contract(meta))
        assert features["action"]["names"][12] == "tick_01.j0"
        frame = lr._frame(episode, meta, 1, meta["pairs"][1])
        np.testing.assert_array_equal(frame["action"], np.arange(300, 600))
        np.testing.assert_array_equal(
            frame["observation.state"], np.r_[np.arange(12) + 1, -np.arange(12)]
        )
        assert frame["observation.images.wrist"][0, 0, 0] == 190
        np.testing.assert_array_equal(frame["observation.depth.onboard"][0, 0, :4], [0, 0, 0, 2])
        with pytest.raises(ValueError, match="Nonconsecutive"):
            lr._frame(episode, meta, 1, meta["pairs"][2])


def test_reject_wrong_mount_and_do_not_overwrite(tmp_path):
    path = tmp_path / "front.zip"
    _episode(path, "one", cameras=("front", "wrist"))
    out = tmp_path / "training"
    with pytest.raises(ValueError, match="onboard"):
        lr.export(lr._archives(path), out)
    assert not out.exists()
    with pytest.raises(ValueError, match="No eligible"):
        lr.export([], out)
    out.mkdir()
    with pytest.raises(FileExistsError):
        lr.export([], out)


def test_duplicate_trial_leaves_no_partial_dataset(tmp_path, monkeypatch):
    from types import SimpleNamespace

    _episode(tmp_path / "one.zip", "same")
    _episode(tmp_path / "two.zip", "same")
    writer = SimpleNamespace(
        add_frame=lambda frame: None, save_episode=lambda: None, finalize=lambda: None
    )
    monkeypatch.setattr(lr, "_writer", lambda *args: writer)
    out = tmp_path / "training"
    with pytest.raises(ValueError, match="Duplicate trial"):
        lr.export(lr._archives(tmp_path), out)
    assert not out.exists()


def test_sdk_reads_multi_episode_export(tmp_path):
    sdk = pytest.importorskip("lerobot.datasets.lerobot_dataset")
    bundle = tmp_path / "vla.zip"
    with ZipFile(bundle, "w") as archive:
        for name in ("one", "two"):
            path = tmp_path / (name + ".zip")
            _episode(path, name)
            archive.write(path, path.name)
    out = tmp_path / "training"
    assert lr.main(["--pairs", str(bundle), "--output", str(out)]) == 0
    meta = json.loads((out / "meta/roboscenario.json").read_text())
    assert meta["action_shape"] == [25, 12]
    assert [e["source"]["trial"] for e in meta["episodes"]] == ["one", "two"]
    assert meta["episodes"][0]["invalid_depth_pixels"] == {"onboard": 9, "wrist": 9}
    ds = sdk.LeRobotDataset(meta["repo_id"], root=out, video_backend="pyav", depth_output_unit="m")
    assert len(ds) == 6 and ds.num_episodes == 2
    assert ds[2]["task"] == "Close one" and ds[3]["task"] == "Close two"
    assert ds[3]["timestamp"].item() == 0
    np.testing.assert_array_equal(ds[2]["action"].numpy(), np.arange(600, 900))
    assert ds[3]["observation.images.wrist"].mean().item() == pytest.approx(180 / 255, abs=0.02)
    assert ds[2]["observation.depth.onboard"][0, 100, 100].item() == pytest.approx(3, abs=0.0013)
    with pytest.raises(ValueError, match="6 video frames for 7 training rows"):
        lr._check_video_lengths(out, 7)
