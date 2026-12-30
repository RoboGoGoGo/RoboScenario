"""Wheel commands drive the axle and all arm links in the same simulation."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

import roboassets as ra
from robophysics.arm import dynamics

from roboscenario.asset_arm import mount_tree
from roboscenario.kitchen import DT
from roboscenario.kitchen.rolling import RollingDrive


def test_turn_drive_and_carry():
    rig = ra.robots.load_robot("mobile_panda")
    base = ra.Place("mobile_panda", rig.asset, (0.4, 0.3, 0), 1.57)
    original = mount_tree(base, rig, parked=True)
    drive = RollingDrive(original)
    world = drive.arm.connect([base], pose=rig.poses["carry"], dt=DT).world
    q0 = original.coordinates("carry")
    q = world.observe()["arm.q"]
    _, _, xyz, rotations = dynamics(original.physics.arm, q0, q0 * 0)
    _, _, positions, axes = dynamics(drive.arm.physics.arm, q, q * 0)
    np.testing.assert_allclose(xyz[1:], positions[4:])
    np.testing.assert_allclose(rotations[1:], axes[4:])
    assert not drive.arm.physics.effort[-3:].any()
    trace = [q]
    for distance, angle in ((0, 1.4), (0.25, 0), (0.2, 0.55)):
        delta = q0 * 0
        delta[:2] = ra.robots.wheel_angles(base.asset, distance, angle)
        for i in range(1, 501):
            u = i / 500
            target = q0 + delta * u**3 * (10 - 15 * u + 6 * u * u)
            rate = delta * (30 * u**2 * (1 - u) ** 2 / (500 * DT))
            state = world.observe()
            torque = drive.torques(state["arm.q"], state["arm.v"], target, rate)
            assert (abs(torque) <= original.physics.effort).all()
            state = world.step({"arm.effort": np.r_[torque, 0.0, 0.0, 0.0]})
            trace.append(state["arm.q"])
        q0 += delta
        base = ra.robots.drive(base, *delta[:2])
        np.testing.assert_allclose(trace[-1][:-3], q0, atol=5e-5)
        np.testing.assert_allclose(drive.root(trace[-1][-3:]), base.root, atol=0.0002)
    path = np.asarray(trace)
    drive.validate(path[:, :-3], path[:, -3:])
    path[720, -2] += 0.001
    with pytest.raises(ValueError, match="odometry"):
        drive.validate(path[:, :-3], path[:, -3:])


def test_crossing_checks_the_fixed_deck_at_the_measured_pose():
    from types import SimpleNamespace

    from roboscenario.kitchen.outcomes import _clear

    rig = ra.robots.load_robot("mobile_panda")
    base = ra.Place("mobile_panda", rig.asset)
    arm = mount_tree(base, rig, parked=True)
    drive = RollingDrive(arm)
    deck = next(p for p in rig.asset.parts if p.name == "deck")
    obstacle = ra.Part("bracket", (0, 0, 0), (0.01, 0.01, 0.01), deck.finish)
    end = (1.5, 0, np.pi / 2)
    # Just below the rear edge of the deck, away from the wheels and arm.
    rear = (drive.root(end) @ [0, 0.40, 0.183, 1])[:3]
    block = ra.Place("post", ra.Asset("post", (obstacle,)), tuple(rear))
    station = SimpleNamespace(
        arm=arm, model=arm.physics, drive=drive, places=(base, block), item="bottle"
    )
    q = np.tile(arm.coordinates("carry"), (11, 1))
    odometry = np.zeros((11, 3))
    trace = dict(q=q, odometry=odometry)
    assert _clear(station, trace, moving=())
    odometry[-1] = end
    assert not _clear(station, trace, moving=())
    # Recheck an individual manipulation whose original local plan was parked.
    station.drive = None
    trace["base_root"] = np.stack([drive.root(p) for p in odometry])
    assert not _clear(station, trace, moving=())


def test_swivel_clearance_uses_the_actual_orientation():
    from roboscenario.kitchen.outcomes import _boxes_overlap

    # The tip of a 45 degree spout is clear of a finger in an empty
    # corner of its axis-aligned envelope. Touching its shaft must fail.
    c = np.sqrt(0.5)
    yaw = np.array([[c, -c, 0], [c, c, 0], [0, 0, 1]])
    finger = np.full(3, 0.01)
    spout = np.array([0.12, 0.01, 0.015])
    for side in (-1, 1):
        delta = np.array([0.06, side * 0.06, 0])
        assert _boxes_overlap(delta, np.eye(3), finger, yaw, spout) == (side == 1)
        assert _boxes_overlap(-delta, yaw, spout, np.eye(3), finger) == (side == 1)
