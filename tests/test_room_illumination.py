"""Light placement must transfer with native architecture, never room coordinates."""

import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.room_illumination import architectural_lights, render_scene

mujoco = pytest.importorskip("mujoco")


def room_xml(*, position="0 0 0", yaw=0, window="window_glass", ceiling="interior_ceiling"):
    return f'''<mujoco><worldbody><body pos="{position}" euler="0 0 {yaw}">
      <geom name="floor" type="box" size="3 3 .05" pos="0 0 -.05"/>
      <geom name="{window}" type="box" size=".65 .009 .51" pos=".25 3.18 1.8" rgba=".7 .8 .9 .2"/>
      <geom name="{ceiling}" type="box" size="3 3 .03" pos="0 0 2.93"/>
      <camera name="overview" pos="0 -2.8 1.7" xyaxes="1 0 0 0 0 1"/>
    </body></worldbody></mujoco>'''


def compile_room(xml):
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return model, data


@pytest.mark.parametrize(
    "window,ceiling",
    [
        ("window_glass", "interior_ceiling"),
        ("window_panel", "laundry_ceiling"),
    ],
)
def test_lights_follow_translated_and_rotated_native_rooms(window, ceiling):
    original = compile_room(room_xml(window=window, ceiling=ceiling))
    moved = compile_room(room_xml(position="5 -4 .3", yaw=67, window=window, ceiling=ceiling))
    a, b = architectural_lights(*original), architectural_lights(*moved)
    transform = np.eye(4)
    transform[:3, :3] = moved[1].xmat[1].reshape(3, 3)
    transform[:3, 3] = [5, -4, 0.3]
    for first, second in zip(a, b, strict=True):
        np.testing.assert_allclose(second["to_world"], transform @ first["to_world"], atol=1e-12)
        assert first["area_m2"] == second["area_m2"]
    daylight = np.array(a[0]["to_world"])
    np.testing.assert_allclose(daylight[:3, 3], [0.25, 3.19, 1.8])
    np.testing.assert_allclose(daylight[:3, 2], [0, -1, 0])
    assert a[0]["area_m2"] == pytest.approx(1.3 * 1.02)
    assert len(a) == 1  # No invented luminous panel below the native ceiling.


def test_no_phantom_window_or_ceiling_in_rooms_without_them():
    model, data = compile_room(
        '<mujoco><worldbody><geom name="floor" type="box" size="3 3 .1"/></worldbody></mujoco>'
    )
    assert architectural_lights(model, data) == []
    model, data = compile_room("<mujoco><worldbody/></mujoco>")
    with pytest.raises(ValueError, match="floor"):
        architectural_lights(model, data)


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_DETAIL_TESTS") != "1", reason="requires isolated detail renderer"
)
def test_actual_render_retains_native_state_and_writes_traceable_artifact(tmp_path):
    scene = SimpleNamespace(xml=room_xml(), lock=lambda: {"scene_sha256": "synthetic-test"})
    output = tmp_path / "render"
    result = render_scene(scene, output, width=64, height=64, spp=2)
    receipt = json.loads((output / "render.json").read_text())
    from PIL import Image

    pixels = np.asarray(Image.open(result["image"]))
    assert pixels.shape == (64, 64, 3) and pixels.std() > 5
    assert receipt["native_integration_state_unchanged"]
    assert receipt["simulation_steps"] == receipt["generated_episodes"] == 0
    assert len(receipt["lights"]) == 1
    assert receipt["denoised"]
    with pytest.raises(ValueError, match="new render directory"):
        render_scene(scene, output, width=64, height=64, spp=2)
