"""Validate metric RGB-D inputs to the curriculum checks."""

import json

import numpy as np
import pytest

from roboscenario.room_rgbd_capture import import_rgbd, read_capture, write_capture


def plane_frame(name="plane", split="mapping", *, width=64, height=48, x=0):
    pose = np.diag([1.0, -1.0, -1.0, 1.0])
    pose[:3, 3] = [x, 0, 1]
    calibration = dict(
        width=width,
        height=height,
        K=[[50, 0, width / 2], [0, 50, height / 2], [0, 0, 1]],
        camera_to_world_cv=pose.tolist(),
        near_clip_m=0.005,
        far_clip_m=10.0,
        fovy_deg=51.282,
    )
    return dict(
        id=name,
        split=split,
        calibration=calibration,
        rgb=np.full((height, width, 3), [120, 180, 80], np.uint8),
        depth_m=np.ones((height, width), np.float32),
        static_mask=np.ones((height, width), bool),
    )


def test_rgbd_import_requires_explicit_metric_scale_and_preserves_split(tmp_path):
    Image = pytest.importorskip("PIL.Image")

    frame = plane_frame()
    Image.fromarray(frame["rgb"]).save(tmp_path / "rgb.png")
    Image.fromarray(np.full((48, 64), 1000, np.uint16)).save(tmp_path / "depth.png")
    manifest = dict(
        schema="roboscenario-rgbd-import-v1",
        pose_units="metres",
        source="analytic test",
        frames=[
            dict(
                id="one",
                split="mapping",
                rgb="rgb.png",
                depth="depth.png",
                depth_units_per_metre=1000,
                **{k: frame["calibration"][k] for k in ("K", "camera_to_world_cv")},
            )
        ],
    )
    path = tmp_path / "input.json"
    path.write_text(json.dumps(manifest))
    import_rgbd(path, tmp_path / "capture")
    metadata, frames = read_capture(tmp_path / "capture", split="mapping")
    assert metadata["provenance"]["kind"] == "external-calibrated-rgbd"
    np.testing.assert_array_equal(frames[0]["depth_m"], 1)
    (tmp_path / "capture/one.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        read_capture(tmp_path / "capture")
    manifest["pose_units"] = "unknown"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="metric"):
        import_rgbd(path, tmp_path / "invalid")


def test_capture_rejects_reflected_pose(tmp_path):
    frame = plane_frame()
    frame["calibration"]["camera_to_world_cv"][0][0] = -1
    with pytest.raises(ValueError, match="right-handed"):
        write_capture(tmp_path / "bad", [frame], provenance={})
