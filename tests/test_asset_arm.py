import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboassets import robots
from robophysics.arm import dynamics

from roboscenario.asset_arm import bind_site, fixed_arm


def test_single_site_matches_all_frames_exactly_for_wrist_ik():
    rig = robots.load_robot("mobile_panda")
    sites = {s.name: bind_site(rig, s.name) for s in rig.asset.sites}
    assert "wrist" in sites
    # IK estimates derivatives from small joint increments. Check the exact
    # float values, including at offsets much smaller than a full joint move.
    for pose in ({}, *rig.poses.values(), {"joint3": -1e-6, "joint7": 0.1}):
        frames = rig.site_frames(pose)
        for name, evaluate in sites.items():
            np.testing.assert_array_equal(evaluate(pose), frames[name])
    with pytest.raises(ValueError, match="Unknown robot joints"):
        sites["wrist"]({"unknown": 1})
    with pytest.raises(ValueError, match="outside its limits"):
        sites["wrist"]({"joint1": 10.0})
    with pytest.raises(ValueError, match="Unknown robot site"):
        bind_site(rig, "unknown")


@pytest.mark.parametrize("name", robots.ARMS)
def test_arm_limits_and_named_poses_match_native_frames(name):
    arm = fixed_arm(name, center=(0.2, -0.3, 0.76), yaw=0.42)
    model = arm.physics
    assert model.spheres == ()
    for joint in arm.rig.joints:
        i = model.joint_names.index(joint.name)
        assert model.speed[i] == pytest.approx(joint.speed)
        assert model.effort[i] == pytest.approx(joint.effort)
        np.testing.assert_allclose(model.limits[i], [joint.lower, joint.upper])
        with pytest.raises(ValueError, match="limits"):
            arm.coordinates({joint.name: joint.upper + 0.01})
    for key, pose in arm.rig.poses.items():
        q = arm.coordinates(key)
        np.testing.assert_equal(q, arm.coordinates(pose))
        _, _, xyz, rotations = dynamics(model.arm, q, np.zeros_like(q))
        poses = arm.rig.transforms(pose)
        for joint in arm.rig.joints:
            i = model.body_names.index(joint.name)
            transform = arm.base.root @ poses[joint.name]
            np.testing.assert_allclose(transform[:3, :3], rotations[i], atol=1e-10)
            np.testing.assert_allclose((transform @ np.r_[joint.origin, 1])[:3], xyz[i], atol=1e-10)


@pytest.mark.parametrize("name", ["scara_pick_robot", "six_axis_robot"])
def test_pad_probes_touch_the_authored_faces_in_every_pose(name):
    arm = fixed_arm(name, center=(0.9, 1, 0.45), yaw=-0.4)
    probes = arm.finger_contacts()
    for pose in arm.rig.poses:
        q = arm.coordinates(pose)
        _, _, xyz, rotations = dynamics(arm.physics.arm, q, np.zeros_like(q))
        for side, group, sign in (("left", probes[:4], 1), ("right", probes[4:], -1)):
            surface = [
                xyz[p.body] + rotations[p.body] @ np.add(p.center, [sign * p.radius, 0, 0])
                for p in group
            ]
            np.testing.assert_allclose(
                np.mean(surface, axis=0), arm.points(pose)[side + "_contact"], atol=1e-10
            )


def test_no_implicit_mounting_for_free_bodies_or_grip_for_suction():
    with pytest.raises(ValueError, match="fixed"):
        fixed_arm("inspection_drone")
    with pytest.raises(ValueError, match="parallel jaw"):
        fixed_arm("cartesian_gantry_robot").finger_contacts()


@pytest.mark.parametrize(
    "room,instance,joint",
    [
        ("slide_assembly", "scara_pick_robot", "shoulder"),
        ("drive_assembly", "six_axis_robot", "waist"),
    ],
)
def test_mount_arm_in_room(room, instance, joint):
    from roboscenario.asset_room import from_environment

    session = from_environment(room).mount_arm(instance)
    before = session.world.state_dict()
    for invalid in ({"forces": 2}, {joint: 1e6}, {joint: np.nan}, {joint: True}):
        with pytest.raises(ValueError):
            session.step(invalid)
        assert session.world.state_dict() == before
    start = session.points()["left_contact"]
    state = session.step({joint: 1})
    idx = session.arm.physics.joint_names.index(joint)
    assert state["arm.effort"][idx] == 1
    assert state["arm.q"][idx] != 0
    assert np.linalg.norm(session.points()["left_contact"] - start) > 1e-9
    assert np.all(session.step({})["arm.effort"] == 0)
    session.world.reset()
    assert session.world.state_dict() == before
