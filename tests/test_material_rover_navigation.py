import mujoco
import numpy as np

from roboscenario.material_rover_control import CartesianMaterialRover


def rover_at(*, x=0, yaw=0, obstacle=False):
    obstacle_xml = '<geom name="cabinet" pos=".4 0 .1" size=".1 .1 .1"/>' if obstacle else ""
    model = mujoco.MjModel.from_xml_string(f'''<mujoco><worldbody>
    <geom name="floor" type="box" pos="0 0 -.06" size="3 3 .06"/>
    {obstacle_xml}<body name="mobilebase0_base" pos="{x} 0 .1">
      <joint name="forward" type="slide" axis="1 0 0"/>
      <joint name="side" type="slide" axis="0 1 0"/>
      <joint name="mobilebase0_joint_mobile_yaw" type="hinge" axis="0 0 1"/>
      <geom name="mobilebase0_shell" type="sphere" size=".1" mass="1"/>
    </body></worldbody><actuator>
    <motor joint="forward"/><motor joint="side"/><motor joint="mobilebase0_joint_mobile_yaw"/>
    </actuator></mujoco>''')
    rover = CartesianMaterialRover.__new__(CartesianMaterialRover)
    rover.mj, rover.model = mujoco, model
    rover.data, rover.drive_scratch = mujoco.MjData(model), mujoco.MjData(model)
    rover.data.qpos[2] = yaw
    mujoco.mj_forward(model, rover.data)
    rover.drive, rover.base = [0, 1, 2], model.body("mobilebase0_base").id
    return rover


def test_drive_follows_current_heading_and_leaves_executing_state_unchanged():
    rover = rover_at(yaw=np.pi / 2)
    before = rover.data.qpos.copy()
    velocity = rover.plan_drive(np.array([0.1, 0, 0]), 0.05)
    np.testing.assert_allclose(velocity, [0, 0.1, 0], atol=1e-14)
    np.testing.assert_array_equal(rover.data.qpos, before)
    assert rover.last_drive["accepted"]


def test_floor_boundary_rejects_predicted_motion():
    rover = rover_at(x=2.64)
    np.testing.assert_array_equal(rover.plan_drive(np.array([0.3, 0, 0]), 0.05), np.zeros(3))
    assert not rover.last_drive["inside_floor"]


def test_predicted_furniture_contact_rejects_motion():
    rover = rover_at(x=0.18, obstacle=True)
    np.testing.assert_array_equal(rover.plan_drive(np.array([0.3, 0, 0]), 0.05), np.zeros(3))
    assert rover.last_drive["collisions"]
