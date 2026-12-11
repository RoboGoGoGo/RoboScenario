"""Room enlargement preserves real object sizes and their support relationships."""

from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario.domestic_model import build
from roboscenario.room_detail import detailed_room_xml
from roboscenario.room_layout import apply_layout


@pytest.mark.parametrize("room", ["living-room", "bedroom"])
def test_rover_layout_changes_space_without_scaling_objects(room):
    original = detailed_room_xml(build(room)[0], room)
    expanded, definition = apply_layout(original, room)
    before, after = ET.fromstring(original), ET.fromstring(expanded)
    floor = after.find("./worldbody/geom[@name='floor']")
    assert list(map(float, floor.get("size").split()))[:2] == [3.4, 3.2]
    assert 4 * 3.4 * 3.2 > 1.9 * (4 * 2.4 * 2.3)
    for body in before.findall("./worldbody/body"):
        current = after.find(f"./worldbody/body[@name='{body.get('name')}']")
        assert current is not None
        old = dict(body.attrib)
        new = dict(current.attrib)
        old.pop("pos", None)
        new.pop("pos", None)
        assert old == new
        assert [ET.tostring(x) for x in body] == [ET.tostring(x) for x in current]
    assert ET.tostring(before.find("asset")) == ET.tostring(after.find("asset"))
    assert ET.tostring(before.find("option")) == ET.tostring(after.find("option"))
    assert definition["intended_clear_route_width_m"] == 1.3
    with pytest.raises(ValueError, match="twice"):
        apply_layout(expanded, room)


@pytest.mark.parametrize(
    "room,pair",
    [
        ("living-room", ("coffee-table", "living-mug")),
        ("bedroom", ("nightstand-right", "bedroom-phone")),
    ],
)
def test_supported_objects_follow_their_furniture(room, pair):
    original = detailed_room_xml(build(room)[0], room)
    expanded, _ = apply_layout(original, room)

    def relative(xml):
        root = ET.fromstring(xml)
        positions = [
            np.array(
                list(map(float, root.find(f"./worldbody/body[@name='{name}']").get("pos").split()))
            )
            for name in pair
        ]
        return positions[1] - positions[0]

    np.testing.assert_allclose(relative(expanded), relative(original), atol=1e-10)


def test_laundry_enlarges_front_and_right_without_moving_work_line():
    from roboscenario.laundry_detail import model_xml

    original = model_xml()
    expanded, _ = apply_layout(original, "laundry")
    before, after = ET.fromstring(original), ET.fromstring(expanded)
    for name in ("washer", "dryer", "utility_sink", "wall_storage", "practice_block"):
        assert ET.tostring(before.find(f"./worldbody/body[@name='{name}']")) == ET.tostring(
            after.find(f"./worldbody/body[@name='{name}']")
        )
    floor = after.find("./worldbody/geom[@name='room_floor']")
    np.testing.assert_allclose(list(map(float, floor.get("size").split()))[:2], [3.05, 2.7])
    np.testing.assert_allclose(list(map(float, floor.get("pos").split()))[:2], [1.0, -1.0])


def test_room_api_resolves_explicit_layout_without_creating_jobs(tmp_path):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    with TestClient(create_app(tmp_path / "workspace", checkout=Path(__file__).parents[1])) as http:
        before = http.get("/api/runs").json()
        for room in ("living-room", "bedroom"):
            original = http.get(f"/api/{room}").json()
            expanded = http.get(f"/api/{room}?layout=rover").json()
            assert original["room_dimensions_m"] == [6.8, 6.4]
            assert expanded["room_dimensions_m"] == [6.8, 6.4]
            assert original["scene_identity"] == expanded["scene_identity"]
            assert original["current"] is True
            assert http.get(f"/api/{room}?layout=unknown").status_code == 400
        original = http.get("/api/laundry").json()
        expanded = http.get("/api/laundry?layout=rover").json()
        assert original["room_dimensions_m"] == [6.1, 5.4]
        assert expanded["room_dimensions_m"] == [6.1, 5.4]
        assert expanded["layout"] == "rover"
        assert http.get("/api/laundry?layout=unknown").status_code == 400
        assert http.get("/api/laundry/previews/overview?layout=unknown").status_code == 400
        assert http.get("/api/runs").json() == before
