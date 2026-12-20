import json
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")
import roboassets as ra
from roboassets.robots import load_robot
from roboassets.sensors import CameraMount, ImuMount

from roboscenario.sensor_capture import audit, capture


def arm_program(root):
    source = root / "program"
    source.mkdir()
    rig = load_robot("six_axis_robot")
    camera = CameraMount(
        "side",
        "waist",
        (0.1, 0.1, 0.1),
        (0, 0, 0),
        (0, 0, 1),
        68,
        width=128,
        height=80,
        on_link=True,
    )
    model = replace(rig.asset, name="lab_arm", sensors=(ImuMount("waist", on_link=True), camera))
    # Change a rating in the saved tree and require that it is enforced.
    rig = replace(rig, asset=model, joints=(replace(rig.joints[0], effort=15), *rig.joints[1:]))
    archive = root / "fixture.zip"
    ra.save_layout(
        archive, "lab", [ra.Place("unit", model, (0, 0, 1)), ra.Place("table", ra.load("table"))]
    )
    doc = dict(
        format="roboscenario.joint-program/1",
        layout="lab",
        instance="unit",
        tree=rig.description(),
        control_hz=250,
        action="joint_effort",
        attempts=[
            dict(joint="waist", target=0.047, tolerance=0.01, commands=[{"waist": effort}] * 20)
            for effort in (12, 0)
        ],
    )
    (source / "manifest.json").write_text(json.dumps(doc))
    return source, archive


def test_unregistered_effort_program(tmp_path):
    source, archive = arm_program(tmp_path)
    dest = tmp_path / "frames"
    capture(source, dest, archive=archive, rate=50, select=["imu"])
    report = audit(source, dest, archive=archive)
    assert report["passed"] == 1 and report["trials"] == 2
    with np.load(dest / "observations/000/000020.npz") as obs:
        assert obs["q"].shape == (8,)
        assert np.linalg.norm(obs["imu_gyro_rad_s"]) > 0.1
    path = source / "manifest.json"
    doc = json.loads(path.read_bytes())
    doc["attempts"][0]["commands"][0]["waist"] = 16
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="limits"):
        audit(source, dest, archive=archive)


def test_articulated_position_replay(tmp_path):
    source = tmp_path / "program"
    source.mkdir()
    archive = tmp_path / "layout.zip"
    model = load_robot("robot_dog").asset
    ra.save_layout(archive, "room", [ra.Place("unit", model)])
    doc = dict(
        format="roboscenario.joint-program/1",
        layout="room",
        instance="unit",
        control_hz=20,
        action="joint_position",
        attempts=[
            dict(
                joint="front_left_hip",
                target=0.1,
                tolerance=0.01,
                commands=[{"front_left_hip": 0.05}, {"front_left_hip": 0.1}],
            )
        ],
    )
    (source / "manifest.json").write_text(json.dumps(doc))
    extra = [dict(kind="imu", name="leg", part="front_left_hip", on_link=True)]
    dest = tmp_path / "frames"
    capture(source, dest, archive=archive, extra=extra, select=["leg", "lidar"])
    assert audit(source, dest, archive=archive)["passed"] == 1
    with np.load(dest / "observations/000/000002.npz") as obs:
        assert obs["q"].shape == (12,)
        assert np.isinf(obs["lidar_range_m"]).all()
        assert np.linalg.norm(obs["leg_gyro_rad_s"]) == pytest.approx(1)
