import json

import numpy as np
import pytest

from roboscenario.camera_rig import View, asset_site_pose, camera_pose


def _world_view():
    return View("front", "world", (1, 0, 1), (0, 0, 0), (0, 0, 1), 60)


def test_world_camera_and_link_pose_use_right_down_forward_coordinates():
    front = _world_view()
    wrist = View("wrist", "tool", (0.08, 0, 0.03), (0, 0, 0.13), (-1, 0, 0), 86)
    local = wrist.description(128)
    parent = np.array([[0, -1, 0, 0.25], [1, 0, 0, 0.4], [0, 0, 1, 0.5], [0, 0, 0, 1]])
    assert View(**json.loads(json.dumps(local["mount"]))) == wrist
    camera = wrist.camera(128, parent)
    np.testing.assert_allclose(
        camera_pose(camera), parent @ local["camera_to_parent_cv"], atol=1e-12
    )
    # Independently reconstruct pixels from the advertised calibration.
    point = (parent @ np.r_[wrist.target_m, 1])[:3] + [0.012, 0.004, 0]
    ray = np.linalg.inv(camera_pose(camera)) @ np.r_[point, 1]
    uvz = local["K"] @ ray[:3]
    uvz[:2] /= uvz[2]
    np.testing.assert_allclose(uvz, camera.project(point), atol=1e-10)
    np.testing.assert_allclose(camera.unproject(uvz), point, atol=1e-10)
    np.testing.assert_array_equal(
        camera_pose(front.camera(128)), front.description(128)["camera_to_parent_cv"]
    )
    with pytest.raises(ValueError, match="World"):
        front.camera(128, parent)
    with pytest.raises(ValueError, match="Missing"):
        wrist.camera(128)
    for invalid in [parent[:3], np.diag([1, -1, 1, 1]), np.diag([2, 2, 2, 1]), parent * np.nan]:
        with pytest.raises(ValueError, match="rigid"):
            wrist.camera(128, invalid)


def test_invalid_views():
    spec = _world_view().description(96)["mount"]
    for change in (
        {"name": "../bad"},
        {"parent": ""},
        {"eye_m": [1, 2]},
        {"target_m": spec["eye_m"]},
        {"eye_m": [1, 0, np.nan]},
        {"up": [0, 0, 0]},
        {"fovy_deg": 180},
        {"near_m": -1},
    ):
        with pytest.raises(ValueError):
            View(**{**spec, **change})


def test_roboassets_lens_follows_its_site_and_all_upstream_joints():
    robots = pytest.importorskip("roboassets.robots")
    robot = robots.load_robot("rg_mobile_duo")
    name = "left_wrist_camera"
    root = np.array([[0, -1, 0, 1], [1, 0, 0, 2], [0, 0, 1, 0], [0, 0, 0, 1]])
    view = View("wrist", name, (0, 0, 0), (0, -1, 0), (0, 0, 1), 75)
    poses = []
    for pose in ("low", "inspect"):
        q = robot.poses[pose]
        parent = asset_site_pose(robot, name, positions=q, root=root)
        lens = view.camera(128, parent)
        np.testing.assert_allclose(
            lens.eye, (root @ np.r_[robot.interaction_points(q)[name], 1])[:3]
        )
        part = robot.part_poses(q)["left_wrist_lens"]
        np.testing.assert_allclose(lens.basis[2], -(root @ part)[:3, 1], atol=1e-10)
        poses.append(parent)
    assert not np.allclose(poses[0][:3, :3], poses[1][:3, :3])
    with pytest.raises(ValueError, match="Unknown RoboAssets"):
        asset_site_pose(robot, "missing")
