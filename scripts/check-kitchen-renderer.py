"""Exercise actual offscreen rendering before launching a native kitchen."""

import mujoco

model = mujoco.MjModel.from_xml_string(
    """
<mujoco>
    <worldbody>
        <light pos="1 -1 2"/>
        <camera name="probe" pos="0 -1 0" xyaxes="1 0 0 0 0 1"/>
        <geom type="sphere" size="0.2" rgba="0.8 0.25 0.1 1"/>
    </worldbody>
</mujoco>
"""
)
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
with mujoco.Renderer(model, height=32, width=32) as renderer:
    renderer.update_scene(data, camera="probe")
    frame = renderer.render()
    if frame.shape != (32, 32, 3) or not frame.any():
        raise RuntimeError("MuJoCo did not produce a visible test frame.")
