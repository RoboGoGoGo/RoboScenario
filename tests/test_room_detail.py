import hashlib
import json
import os
from xml.etree import ElementTree as ET

import pytest

from roboscenario.domestic_model import build
from roboscenario.room_detail import ROOT, detailed_room_xml


def test_detailed_profile_preserves_recorded_model_and_packages_source_provenance():
    original, _ = build("living-room")
    detailed = detailed_room_xml(original)
    assert build("living-room")[0] == original
    root = ET.fromstring(detailed)
    for slug in ("Sofa_01", "ArmChair_01", "modern_coffee_table_01"):
        manifest = json.loads((ROOT / slug / "manifest.json").read_text())
        assert manifest["license"] == "CC0-1.0" and manifest["geometry_decimated"] is False
        assert manifest["collision_meshes"]
        for name, expected in manifest["files"].items():
            assert hashlib.sha256((ROOT / slug / name).read_bytes()).hexdigest() == expected
        assert "\nvt " in (ROOT / slug / "part-00.obj").read_text()
    for name in ("sofa", "armchair", "coffee-table"):
        body = root.find(f".//body[@name='{name}']")
        assert any(g.get("group") == "3" for g in body.findall("geom"))
        assert any(g.get("contype") == "0" and g.get("group") == "1" for g in body.findall("geom"))

    bedroom, _ = build("bedroom")
    root = ET.fromstring(detailed_room_xml(bedroom, "bedroom"))
    chair = root.find(".//body[@name='desk-chair']")
    assert chair.find("freejoint") is not None
    contacts = [g for g in chair.findall("geom") if g.get("group") == "3"]
    assert sum(float(g.get("mass")) for g in contacts) == pytest.approx(3)
    manifest = json.loads((ROOT / "dining_chair_02/manifest.json").read_text())
    assert manifest["geometry_decimated"] is False and manifest["parts"][0]["faces"] == 22013
    for name, expected in manifest["files"].items():
        assert (
            hashlib.sha256((ROOT / "dining_chair_02" / name).read_bytes()).hexdigest() == expected
        )
    assert build("bedroom")[0] == bedroom


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="requires native MuJoCo"
)
def test_detailed_room_loose_objects_settle_on_real_support():
    import mujoco
    import numpy as np

    from roboscenario.domestic import DomesticRoom

    room = DomesticRoom("living-room", 4101)
    try:
        assert np.isfinite(room.data.qpos).all()
        assert not any(w.number for w in room.data.warning)
        for name, body in room.hands.bodies.items():
            assert room.hands._supported(body), name
        assert room.model.ngeom > 0 and room.data.time > 0
        assert not room.data.xfrc_applied.any() and not room.data.qfrc_applied.any()
        assert mujoco.__version__
    finally:
        room.close()
