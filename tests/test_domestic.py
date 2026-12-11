import math
from pathlib import Path

import pytest

from roboscenario.domestic_model import ROOMS, build


def test_television_power_changes_its_display_and_resets_without_touching_lamps():
    pytest.importorskip("mujoco")
    import numpy as np

    from roboscenario.domestic import DomesticRoom

    room = DomesticRoom("living-room", 4101)
    try:
        original_rgba = room.model.mat_rgba.copy()
        original_emission = room.model.mat_emission.copy()
        original_lights = room.model.light_active.copy()
        original_qpos = room.data.qpos.copy()
        assert room.fraction("television") == 0
        room.move_fixture("television", True)
        assert room.fraction("television") == 1
        assert not room.switches["reading-lamp"]
        for i in range(7):
            material = room.model.material(f"tv_bar_material_{i}").id
            assert room.model.mat_rgba[material, 3] == 1
            assert room.model.mat_emission[material] > 0
        changed = np.flatnonzero(
            np.any(room.model.mat_rgba != original_rgba, axis=1)
            | (room.model.mat_emission != original_emission)
        )
        assert changed.size and all(room.model.material(i).name.startswith("tv_") for i in changed)
        np.testing.assert_array_equal(room.data.qpos, original_qpos)
        room.move_fixture("television", False)
        np.testing.assert_array_equal(room.model.mat_rgba, original_rgba)
        np.testing.assert_array_equal(room.model.mat_emission, original_emission)
        np.testing.assert_array_equal(room.model.light_active, original_lights)
        room.move_fixture("television", True)
        room.reset(4101)
        assert room.fraction("television") == 0
        np.testing.assert_array_equal(room.model.mat_rgba, original_rgba)
    finally:
        room.close()


def test_a_held_lamp_can_be_switched_without_releasing_it():
    pytest.importorskip("mujoco")
    from roboscenario.domestic import DomesticRoom

    room = DomesticRoom("living-room", 4101)
    try:
        room.hands.select("reading-lamp")
        room.hands.pick()
        for on in (True, False):
            room.move_fixture("reading-lamp", on)
            assert room.hands.held == "reading-lamp"
            assert room.switches["reading-lamp"] is on
        room.hands.release(place=True)
        assert room.hands.held is None
    finally:
        room.close()


def test_fabric_uses_a_separate_matte_material_and_surface_uvs():
    from xml.etree import ElementTree as ET

    xml, _ = build("living-room")
    root = ET.fromstring(xml)
    sofa = root.find(".//geom[@name='sofa_seat_0']")
    material = root.find(f"asset/material[@name='{sofa.get('material')}']")
    assert sofa.get("material") == "fabric_cream"
    assert float(material.get("specular")) < 0.03
    assert material.get("texture").startswith("fabric_weave_")
    for color in ("cream", "linen"):
        assert root.find(f"asset/material[@name='{color}']").get("texture") is None
    mesh = root.find(f"asset/mesh[@name='{sofa.get('mesh')}']")
    assert len(mesh.get("texcoord").split()) * 3 == len(mesh.get("vertex").split()) * 2
    assert len(mesh.get("normal").split()) == len(mesh.get("vertex").split())
    assert root.find(".//geom[@name='sofa_seat_0_contact']").get("size") == "0.329 0.3478 0.0658"


def test_mug_has_a_real_open_cavity_and_graspable_handle():
    mj = pytest.importorskip("mujoco")
    from roboscenario.domestic_assets import build_prop
    from roboscenario.domestic_geometry import Builder

    b = Builder("mug-contact-check")
    build_prop(b, dict(id="mug", kind="mug", pos=(0, 0, 0), half=(0.07, 0.055, 0.055), mass=0.2))
    from xml.etree.ElementTree import SubElement

    probe = b.body("probe", (0, 0, 0.06))
    SubElement(probe, "freejoint", name="probe_free")
    b.geom(probe, "probe_contact", "sphere", (0.003,), (0, 0, 0), "red", mass=".01")
    model = mj.MjModel.from_xml_string(b.xml())
    data = mj.MjData(model)
    q = int(model.joint("probe_free").qposadr[0])
    probe_id = model.geom("probe_contact").id

    def touched(point):
        data.qpos[q : q + 3] = point
        mj.mj_forward(model, data)
        return [
            model.geom(c.geom2 if c.geom1 == probe_id else c.geom1).name
            for c in data.contact[: data.ncon]
            if probe_id in (c.geom1, c.geom2)
        ]

    assert not touched((0, 0, 0.06)), "The ceramic cavity must remain empty."
    assert not touched((0.055, 0, 0.06)), "The handle opening must remain empty."
    assert any("_cup_wall_" in name for name in touched((0.042, 0, 0.06)))
    assert any("_handle_" in name for name in touched((0.07, 0, 0.06)))
    assert "mug_cup_bottom" in touched((0, 0, 0.01))


def test_lamp_shade_is_open_but_shell_stem_and_bulb_are_physical():
    mj = pytest.importorskip("mujoco")
    from xml.etree.ElementTree import SubElement

    from roboscenario.domestic_assets import build_prop
    from roboscenario.domestic_geometry import Builder

    b = Builder("lamp-contact-check")
    build_prop(b, dict(id="lamp", kind="lamp", pos=(0, 0, 0), half=(0.13, 0.13, 0.22), mass=0.55))
    probe = b.body("probe", (0, 0, 0.37))
    SubElement(probe, "freejoint", name="probe_free")
    b.geom(probe, "probe_contact", "sphere", (0.002,), (0, 0, 0), "red", mass=".01")
    model = mj.MjModel.from_xml_string(b.xml())
    data = mj.MjData(model)
    q = int(model.joint("probe_free").qposadr[0])
    probe_id = model.geom("probe_contact").id

    def touched(point):
        data.qpos[q : q + 3] = point
        mj.mj_forward(model, data)
        return [
            model.geom(c.geom2 if c.geom1 == probe_id else c.geom1).name
            for c in data.contact[: data.ncon]
            if probe_id in (c.geom1, c.geom2)
        ]

    assert not touched((0.05, 0, 0.35)), "The shade must have an empty interior."
    assert not touched((0, 0, 0.40)), "The top opening must remain open."
    assert any("_shade_sector_" in name for name in touched((0.0995, 0, 0.35)))
    assert "lamp_stem" in touched((0, 0, 0.235))
    assert "lamp_bulb" in touched((0, 0, 0.33))


@pytest.mark.parametrize("room", ROOMS)
def test_storage_handles_leave_physical_space_for_fingers(room):
    mj = pytest.importorskip("mujoco")
    from xml.etree import ElementTree as ET

    import numpy as np

    xml, fixtures = build(room)
    root = ET.fromstring(xml)
    probe = ET.SubElement(root.find("worldbody"), "body", name="finger_probe")
    ET.SubElement(probe, "freejoint", name="finger_probe_free")
    ET.SubElement(probe, "geom", name="finger_probe_geom", type="sphere", size=".01", mass=".01")
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mj.MjData(model)
    q = int(model.joint("finger_probe_free").qposadr[0])
    finger = model.geom("finger_probe_geom").id
    for fixture in fixtures:
        if not fixture.get("joint"):
            continue
        mj.mj_forward(model, data)
        handle = model.geom(fixture["handle"]).id
        assert model.geom_contype[handle] or model.geom_conaffinity[handle]
        normal = data.xmat[model.body(fixture["body"]).id].reshape(3, 3) @ np.asarray(
            fixture.get("grasp_normal", [0.0, -1.0, 0])
        )
        data.qpos[q : q + 3] = data.geom_xpos[handle] - normal * 0.025
        mj.mj_forward(model, data)
        hits = [
            model.geom(c.geom2 if c.geom1 == finger else c.geom1).name
            for c in data.contact[: data.ncon]
            if finger in (c.geom1, c.geom2)
        ]
        assert not hits, (fixture["id"], hits)


@pytest.mark.parametrize("storage,carried", [("dresser-top", True), ("wardrobe-left", False)])
def test_open_storage_initialization_keeps_contents_on_their_support(storage, carried):
    mj = pytest.importorskip("mujoco")
    import numpy as np

    from roboscenario.household_robot import initialize_storage

    xml, fixtures = build("bedroom")
    fixture = next(f for f in fixtures if f["id"] == storage)
    contents = [p["id"] for p in ROOMS["bedroom"]["props"] if p.get("gate") == storage]
    fixture = {**fixture, "contents": contents}
    assert contents
    model = mj.MjModel.from_xml_string(xml)
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    content = model.body(contents[0]).id
    moving = model.body(fixture["body"]).id
    original = data.xpos[content].copy()
    relative = data.xpos[content] - data.xpos[moving]
    joint = model.joint(fixture["joint"])
    initialize_storage(model, data, fixture, float(joint.range[0] + 0.92 * np.diff(joint.range)[0]))
    if carried:
        assert np.allclose(data.xpos[content] - data.xpos[moving], relative)
        assert np.linalg.norm(data.xpos[content] - original) > 0.30
    else:
        assert np.array_equal(data.xpos[content], original)
    assert not np.any(data.qvel) and not np.any(data.xfrc_applied) and not np.any(data.qfrc_applied)


@pytest.mark.parametrize("room", ROOMS)
def test_storage_swing_and_handle_approach_stay_clear_of_room_walls(room):
    mj = pytest.importorskip("mujoco")
    from xml.etree import ElementTree as ET

    import numpy as np

    xml, fixtures = build(room)
    root = ET.fromstring(xml)
    probe = ET.SubElement(root.find("worldbody"), "body", name="hand_probe")
    ET.SubElement(probe, "freejoint", name="hand_probe_free")
    ET.SubElement(probe, "geom", name="hand_probe_geom", type="sphere", size=".04", mass=".1")
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mj.MjData(model)
    q = int(model.joint("hand_probe_free").qposadr[0])
    finger = model.geom("hand_probe_geom").id
    walls = {model.geom(name).id for name in ("left_wall", "right_wall", "rear_wall")}
    failures = []
    for fixture in fixtures:
        if not fixture.get("joint"):
            continue
        joint = model.joint(fixture["joint"])
        moving = model.body(fixture["body"]).id
        geoms = set(np.flatnonzero(model.geom_bodyid == moving)) | {finger}
        for fraction in np.linspace(0, 1, 11):
            data.qpos[:] = model.qpos0
            data.qpos[joint.qposadr[0]] = joint.range[0] + fraction * np.diff(joint.range)[0]
            mj.mj_forward(model, data)
            normal = data.xmat[moving].reshape(3, 3) @ np.asarray(
                fixture.get("grasp_normal", [0.0, -1.0, 0])
            )
            data.qpos[q : q + 3] = data.geom_xpos[model.geom(fixture["handle"]).id] + normal * 0.06
            mj.mj_forward(model, data)
            for c in data.contact[: data.ncon]:
                if c.dist < -0.001 and (
                    (c.geom1 in geoms and c.geom2 in walls)
                    or (c.geom2 in geoms and c.geom1 in walls)
                ):
                    failures.append(
                        (
                            fixture["id"],
                            float(fraction),
                            model.geom(c.geom1).name,
                            model.geom(c.geom2).name,
                            float(c.dist),
                        )
                    )
    assert not failures, failures


@pytest.mark.parametrize("kind", ROOMS)
def test_room_inventory_has_native_bodies_and_real_storage_gates(kind):
    from xml.etree import ElementTree

    xml, fixtures = build(kind)
    model = ElementTree.fromstring(xml)
    props = ROOMS[kind]["props"]
    ids = [p["id"] for p in props] + [f["id"] for f in fixtures]
    assert len(ids) == len(set(ids))
    for p in props:
        assert model.find(f".//body[@name='{p['id']}']/freejoint") is not None
        if p.get("gate"):
            gate = next(f for f in fixtures if f["id"] == p["gate"])
            assert model.find(f".//joint[@name='{gate['joint']}']") is not None


def test_all_toys_remain_stored_after_cleanup_from_closed_chest():
    pytest.importorskip("mujoco")
    from roboscenario.domestic import DomesticRoom

    room = DomesticRoom("living-room", 4101)
    try:
        assert room.fraction("toy-chest") < 0.03
        toys = [p["id"] for p in room.spec["props"] if p.get("toy")]
        for name in toys:
            room.hands.select(name)
            room.hands.pick()
            room.put_away()
            assert room.hands.held is None
        assert room.state()["task"]["stored"] == toys
        room.move_fixture("toy-chest", False)
        assert room.fraction("toy-chest") < 0.04
        assert room.state()["task"]["stored"] == toys
        room.hands.select("toy-car")
        with pytest.raises(ValueError, match="Open"):
            room.hands.pick()
        # Rotating a sphere doesn't change its physical containment bounds.
        q = int(room.model.joint("play-ball_free").qposadr[0])
        before = room.bounds("play-ball")
        room.data.qpos[q + 3 : q + 7] = [math.cos(0.6), 0, 0, math.sin(0.6)]
        room.mj.mj_forward(room.model, room.data)
        after = room.bounds("play-ball")
        assert room.np.allclose(before, after, atol=1e-6)
    finally:
        room.close()


def test_wardrobe_contents_require_open_storage_then_withdraw_clear():
    pytest.importorskip("mujoco")
    from roboscenario.domestic import DomesticRoom

    room = DomesticRoom("bedroom", 5101)
    try:
        room.hands.select("wardrobe-linen")
        with pytest.raises(ValueError, match="Open"):
            room.hands.pick()
        room.move_fixture("wardrobe-left", True)
        body = room.hands.bodies["wardrobe-linen"]
        start = room.data.xipos[body].copy()
        room.hands.pick()
        assert room.hands.held == "wardrobe-linen"
        assert start[1] - room.data.xipos[body, 1] > 0.35
        room.hands.release(place=True)
        assert room.hands._supported(body)
    finally:
        room.close()


@pytest.mark.parametrize("kind", ROOMS)
def test_room_pages_catalog_and_process_protocol(tmp_path, monkeypatch, kind):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    launcher = tmp_path / "room.sh"
    launcher.write_text('while IFS= read -r row; do\n printf \'{"reply":%s}\\n\' "$row"\ndone\n')
    monkeypatch.setattr("roboscenario.domestic_web.native_room_runner", lambda *_: launcher)
    checkout = Path(__file__).resolve().parents[1]
    with TestClient(create_app(tmp_path / "workspace", checkout=checkout)) as http:
        page = http.get("/" + kind)
        assert page.status_code == 200 and f'data-room="{kind}"' in page.text
        catalog = http.get("/api/" + kind).json()
        assert catalog["runtime_ready"] and len(catalog["assets"]) >= 17
        base = "/api/" + kind + "/interaction"
        assert http.post(base, json={"seed": True}).status_code == 400
        reply = http.post(base, json={"seed": ROOMS[kind]["seeds"][0], "view": "overview"})
        assert reply.status_code == 201
        session = base + "/" + reply.json()["session"]
        assert (
            http.post(
                session, content='{"nudge":[1e999,0]}', headers={"content-type": "application/json"}
            ).status_code
            == 400
        )
        assert http.post(session, json={"fixture": "missing", "open": True}).status_code == 400
        assert http.post(session, json={"action": "pick"}).json()["reply"] == {"action": "pick"}
        assert http.post(session + "/stop").status_code == 204
        assert http.post(session, json={"action": "pick"}).status_code == 404
