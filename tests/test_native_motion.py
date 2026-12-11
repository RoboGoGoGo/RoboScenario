"""Optional native geometry checks for the CPU joint planner; no recordings."""

import os
import unittest

import numpy as np


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_MOTION_TESTS") == "1", "requires native motion profile"
)
class NativeMotionTests(unittest.TestCase):
    def test_joint_planner_routes_around_native_obstacle_without_changing_state(self):
        import mujoco

        from roboscenario.native_motion import NativeJointPlanner

        model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
          <geom name="obstacle" type="box" pos="0 0 .2" size=".2 .3 .2"/>
          <body name="robot" pos="0 0 .2">
            <joint name="x" type="slide" axis="1 0 0" range="-1 1"/>
            <joint name="y" type="slide" axis="0 1 0" range="-1 1"/>
            <geom name="robot-shape" type="sphere" size=".08" mass="1"/>
          </body></worldbody></mujoco>""")
        data = mujoco.MjData(model)
        data.qpos[:] = [-0.7, 0]
        mujoco.mj_forward(model, data)
        before = data.qpos.copy()
        clock = float(data.time)
        planner = NativeJointPlanner(model, data, [0, 1], [model.geom("robot-shape").id])
        assert not planner.valid([0, 0])
        plan = planner.plan([-0.7, 0], [0.7, 0], seconds=2)
        assert "RRTConnect" in plan.algorithm
        assert np.allclose(plan.positions[0], [-0.7, 0]) and np.allclose(
            plan.positions[-1], [0.7, 0]
        )
        assert abs(plan.positions[:, 1]).max() > 0.38
        assert all(planner.valid(q) for q in plan.positions)
        assert np.linalg.norm(np.diff(plan.positions, axis=0), axis=1).max() <= 0.010001
        assert np.array_equal(data.qpos, before) and float(data.time) == clock

    def test_arm_planning_preserves_unplanned_gripper_contact(self):
        import mujoco

        from roboscenario.native_motion import NativeJointPlanner

        model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
          <geom name="obstacle" type="box" pos="0 0 .2" size=".2 .3 .2"/>
          <body pos="0 0 .2">
            <joint name="x" type="slide" axis="1 0 0" range="-1 1"/>
            <joint name="y" type="slide" axis="0 1 0" range="-1 1"/>
            <geom name="palm" type="sphere" size=".03" mass="1"/>
            <body pos="-.02 0 .1"><joint name="left" type="slide" axis="1 0 0" range="0 .04"/>
              <geom name="left-pad" type="box" size=".025 .02 .02" mass=".1"/></body>
            <body pos=".02 0 .1"><joint name="right" type="slide" axis="1 0 0" range="-.04 0"/>
              <geom name="right-pad" type="box" size=".025 .02 .02" mass=".1"/></body>
          </body></worldbody></mujoco>""")
        data = mujoco.MjData(model)
        data.qpos[:2] = [-0.7, 0]
        mujoco.mj_forward(model, data)
        assert data.ncon > 0
        planner = NativeJointPlanner(
            model, data, [0, 1], [model.geom(n).id for n in ("palm", "left-pad", "right-pad")]
        )
        assert planner.valid([-0.7, 0])
        assert not planner.valid([0, 0])
        plan = planner.plan([-0.7, 0], [0.7, 0], seconds=2)
        assert all(planner.valid(q) for q in plan.positions)
        assert np.all(data.qpos[2:] == 0)

    def test_live_observation_refreshes_unplanned_jaws_without_advancing_physics(self):
        import mujoco

        from roboscenario.native_motion import NativeJointPlanner

        model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
          <geom name="wall" type="box" pos="0 .15 .2" size=".1 .02 .1"/>
          <body pos="0 0 .2"><joint name="arm" type="slide" axis="1 0 0" range="-1 1"/>
            <inertial pos="0 0 0" mass="1" diaginertia=".01 .01 .01"/>
            <body><joint name="jaw" type="slide" axis="0 1 0" range="0 .2"/>
              <geom name="pad" type="sphere" size=".03" mass=".1"/>
            </body></body></worldbody></mujoco>""")
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        planner = NativeJointPlanner(model, data, [0], [model.geom("pad").id])
        assert planner.valid([0])
        data.qpos[1] = 0.14
        mujoco.mj_forward(model, data)
        clock, coordinates = float(data.time), data.qpos.copy()
        planner.observe(data)
        assert not planner.valid([0])
        assert np.array_equal(data.qpos, coordinates) and float(data.time) == clock


if __name__ == "__main__":
    unittest.main()
