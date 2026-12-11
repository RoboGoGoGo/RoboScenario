"""Native force limits, real obstruction and cancellation for incremental fixtures."""

from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.native_fixture_drive import FixtureDrives


def make_room(*, obstruction=False):
    mj = pytest.importorskip("mujoco")
    wall = '<geom name="wall" type="box" pos=".2 0 0" size=".02 .15 .15"/>' if obstruction else ""
    model = mj.MjModel.from_xml_string(
        """<mujoco><compiler autolimits="true"/>
      <option timestep=".002" gravity="0 0 0" integrator="implicitfast"/>
      <worldbody>"""
        + wall
        + """<body name="drawer"><joint name="travel" type="slide"
      axis="1 0 0" range="0 .3" damping="4"/>
      <geom type="box" size=".05 .05 .05" mass="1"/></body></worldbody></mujoco>"""
    )
    return SimpleNamespace(
        model=model,
        data=mj.MjData(model),
        mj=mj,
        np=np,
        message="",
        fixtures={
            "drawer": dict(
                name="Drawer",
                joint="travel",
                manual_drive=dict(kp=120.0, kd=12.0, force=5.0, speed=0.15),
            )
        },
    )


def finish(room, drive):
    peak = 0.0
    for _ in range(5000):
        drive.before_step()
        peak = max(peak, float(abs(room.data.qfrc_applied).max()))
        room.mj.mj_step(room.model, room.data)
        if not drive.goals:
            break
    assert not drive.goals
    assert peak <= 5.0
    assert not room.data.qfrc_applied.any()
    assert not any(w.number for w in room.data.warning)


def test_drawer_reaches_both_targets_using_bounded_native_force():
    room = make_room()
    drive = FixtureDrives(room)
    drive.start("drawer", True)
    finish(room, drive)
    assert room.data.qpos[0] > 0.285 and "reached" in room.message
    drive.start("drawer", False)
    finish(room, drive)
    assert abs(room.data.qpos[0]) < 0.003 and "reached" in room.message


def test_obstruction_stops_motion_and_clears_applied_force():
    room = make_room(obstruction=True)
    drive = FixtureDrives(room)
    drive.start("drawer", True)
    finish(room, drive)
    assert 0.12 < room.data.qpos[0] < 0.15
    assert "stopped before" in room.message


def test_cancel_clears_force_without_editing_the_native_pose():
    room = make_room()
    drive = FixtureDrives(room)
    drive.start("drawer", True)
    for _ in range(100):
        drive.before_step()
        room.mj.mj_step(room.model, room.data)
    pose = room.data.qpos.copy()
    assert room.data.qfrc_applied.any()
    drive.cancel()
    assert not drive.goals and not room.data.qfrc_applied.any()
    assert np.array_equal(pose, room.data.qpos)
