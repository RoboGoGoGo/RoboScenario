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
