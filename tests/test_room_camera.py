from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.room_camera import move_camera, validate_camera

CAMERA = dict(target=[0, 0.4, 1], distance=2, azimuth=90, elevation=-30, fovy=65)


def test_floor_level_focus_is_valid():
    camera = dict(CAMERA, target=[0, 0, 0.03])
    assert validate_camera(camera) is camera


@pytest.mark.parametrize(
    "change",
    [
        {"distance": float("nan")},
        {"distance": True},
        {"target": [0, 0]},
        {"target": [0, 0, -1]},
        {"fovy": 180},
        {"elevation": 0},
        {"extra": 1},
    ],
)
def test_bad_camera_is_rejected(change):
    with pytest.raises(ValueError):
        validate_camera(dict(CAMERA, **change))


def test_camera_move_keeps_complete_native_state_and_solver_caches():
    mj = pytest.importorskip("mujoco")
    model = mj.MjModel.from_xml_string("""<mujoco><worldbody>
      <geom name="interior_ceiling" type="box" pos="0 0 2.93" size="3 3 .03"/>
      <body pos="0 0 .4"><freejoint/><geom type="sphere" size=".1" mass="1"/></body>
    </worldbody></mujoco>""")
    data = mj.MjData(model)
    mj.mj_step(model, data, nstep=5)
    data.qacc[:] = 123
    data.qacc_warmstart[:] = 0.456
    signature = mj.mjtState.mjSTATE_INTEGRATION
    before = np.empty(mj.mj_stateSize(model, signature))
    mj.mj_getState(model, data, before, signature)
    caches = {
        name: getattr(data, name).copy()
        for name in ("qacc", "qacc_warmstart", "efc_force", "qfrc_constraint")
    }
    room = SimpleNamespace(model=model, data=data)

    def render_frame():
        mj.mj_forward(model, room.data)
        return {"time_s": room.data.time}

    room.frame = render_frame
    result = move_camera(room, CAMERA)
    after = np.empty_like(before)
    mj.mj_getState(model, data, after, signature)
    np.testing.assert_array_equal(before, after)
    for name, value in caches.items():
        np.testing.assert_array_equal(getattr(data, name), value)
    assert result["room_camera"] == CAMERA
    assert model.vis.global_.fovy == 65
    assert room.orbit.distance == 2
    assert room.data is data


def test_orbit_pose_and_lens_match_the_native_picking_camera():
    mj = pytest.importorskip("mujoco")
    model = mj.MjModel.from_xml_string("""<mujoco><worldbody>
      <geom name="interior_ceiling" type="box" pos="0 0 2.93" size="3 3 .03"/>
    </worldbody></mujoco>""")
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    room = SimpleNamespace(model=model, data=data)
    scene = mj.MjvScene(model, maxgeom=100)

    def render_frame():
        mj.mjv_updateScene(
            model, room.data, mj.MjvOption(), None, room.orbit, mj.mjtCatBit.mjCAT_ALL, scene
        )
        return {}

    room.frame = render_frame
    requested = dict(CAMERA, distance=4, elevation=-35, fovy=78)
    result = move_camera(room, requested)["room_camera"]
    azimuth = np.deg2rad(result["azimuth"] - 180)
    elevation = np.deg2rad(-result["elevation"])
    expected = np.array(result["target"]) + result["distance"] * np.array(
        [
            np.cos(elevation) * np.cos(azimuth),
            np.cos(elevation) * np.sin(azimuth),
            np.sin(elevation),
        ]
    )
    actual = mj.mjv_averageCamera(scene.camera[0], scene.camera[1])
    np.testing.assert_allclose(actual.pos, expected, atol=1e-6)
    assert actual.pos[2] <= 2.780001
    fovy = np.rad2deg(
        2 * np.arctan((actual.frustum_top - actual.frustum_bottom) / (2 * actual.frustum_near))
    )
    assert fovy == pytest.approx(78, abs=1e-5)


def test_camera_endpoint_validates_before_sending_to_the_manual_worker():
    from fastapi import FastAPI, HTTPException

    from roboscenario.room_camera_web import install_room_camera

    calls = []

    def update(session, command):
        if session != "live":
            raise KeyError(session)
        calls.append(command)
        return {"session": session, "recording": False}

    live = SimpleNamespace(_launch=lambda *args, **kwargs: None, _update=update)
    app = FastAPI()
    install_room_camera(app, {"bedroom": live})
    endpoint = next(r.endpoint for r in app.routes if r.path == "/api/{kind}/camera/{session}")
    assert endpoint("bedroom", "live", CAMERA) == {"session": "live", "recording": False}
    assert calls == [{"camera_pose": CAMERA}]
    with pytest.raises(HTTPException) as invalid:
        endpoint("bedroom", "live", dict(CAMERA, distance=-1))
    assert invalid.value.status_code == 400 and len(calls) == 1
    with pytest.raises(HTTPException) as ended:
        endpoint("bedroom", "ended", CAMERA)
    assert ended.value.status_code == 404
