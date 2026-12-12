"""Saved RGB-D bundles retain metric correspondence and reject altered files."""

import hashlib

import numpy as np
import pytest

from roboscenario.room_observation_export import (
    verify_observation_bundle,
    write_observation_bundle,
)


def test_bundle_verification_and_modified_depth_rejection(tmp_path):
    state = np.array([0.0, 1.0, 2.0])
    calibration = dict(
        name="camera",
        width=4,
        height=3,
        K=[[2, 0, 2], [0, 2, 1.5], [0, 0, 1]],
        camera_to_world_cv=np.eye(4).tolist(),
        world_to_camera_cv=np.eye(4).tolist(),
        near_clip_m=0.005,
        far_clip_m=30,
    )
    depth = np.full((3, 4), 2, dtype=np.float32)
    depth[0, 0] = np.nan
    observation = dict(
        rgb=np.full((3, 4, 3), 120, dtype=np.uint8),
        depth_m=depth,
        normals_world=np.tile([0.0, 0.0, -1.0], (3, 4, 1)),
        calibration=calibration,
        **{
            key: np.ones((3, 4), dtype=np.int32)
            for key in ("geom_id", "body_id", "flex_id", "skin_id")
        },
    )
    receipt = dict(
        schema="roboscenario-room-observation-v1",
        time_s=0,
        width=4,
        height=3,
        illumination="daylight",
        synchronized_camera_names=["camera"],
        state_sha256=hashlib.sha256(state.tobytes()).hexdigest(),
    )
    output = tmp_path / "bundle"
    write_observation_bundle(
        output,
        dict(camera=observation),
        state,
        receipt,
        room="bedroom",
        scene_lock=dict(scene_sha256="test-scene"),
        native_model_sha256="test-model",
    )
    result = verify_observation_bundle(output)
    assert result["passed"] and result["cameras"] == ["camera"]
    with pytest.raises(FileExistsError):
        write_observation_bundle(
            output, {}, state, receipt, room="bedroom", scene_lock={}, native_model_sha256="test"
        )
    (output / "camera/geometry.npz").write_bytes(b"modified")
    with pytest.raises(ValueError, match="changed"):
        verify_observation_bundle(output)
