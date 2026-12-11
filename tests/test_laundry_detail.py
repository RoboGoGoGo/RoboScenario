"""Source-detail laundry profile and its real, unobstructed basket opening."""

import hashlib
import json
import os
import unittest
from xml.etree import ElementTree as ET


class LaundryDetailAssetTests(unittest.TestCase):
    def test_source_mesh_open_contacts_and_camera_architecture(self):
        from roboscenario.laundry_detail import model_xml
        from roboscenario.laundry_model import model_xml as original
        from roboscenario.room_detail import ROOT

        before = original()
        root = ET.fromstring(model_xml())
        assert original() == before
        basket = root.find(".//body[@name='supply_basket']")
        assert basket.find("freejoint") is not None
        contacts = [g for g in basket.findall("geom") if g.get("group") == "3"]
        assert abs(sum(float(g.get("mass")) for g in contacts) - 0.35) < 1e-10
        assert (
            len([g for g in contacts if g.get("name", "").startswith("supply_basket_wall_")]) == 64
        )
        assert root.find(".//geom[@name='laundry_ceiling']") is not None
        assert (
            max(float(c.get("pos").split()[2]) for c in root.findall("worldbody/camera")) <= 2.50001
        )
        folder = ROOT / "wicker_basket_01"
        receipt = json.loads((folder / "manifest.json").read_text())
        assert receipt["license"] == "CC0-1.0" and receipt["geometry_decimated"] is False
        assert sum(p["faces"] for p in receipt["parts"]) == 22276
        for name, digest in receipt["files"].items():
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
        for slug, count in (("bleach_bottle", 4052), ("multi_cleaner_bottle", 6792)):
            folder = ROOT / slug
            receipt = json.loads((folder / "manifest.json").read_text())
            assert receipt["geometry_decimated"] is False
            assert sum(part["faces"] for part in receipt["parts"]) == count
            for name, digest in receipt["files"].items():
                assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_LAUNDRY_DETAIL_TESTS") == "1", "requires native household runtime"
)
class NativeLaundryOpeningTests(unittest.TestCase):
    def test_block_falls_to_actual_basket_floor(self):
        import mujoco
        import numpy as np

        from roboscenario.laundry_detail import model_xml

        root = ET.fromstring(model_xml())
        body = ET.SubElement(
            root.find("worldbody"), "body", name="test_block", pos="1.68 1.47 2.19"
        )
        ET.SubElement(body, "freejoint")
        ET.SubElement(
            body, "geom", name="test_block_contact", type="box", size=".03 .025 .015", mass=".05"
        )
        model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        data = mujoco.MjData(model)
        mujoco.mj_step(model, data, nstep=1500)
        mujoco.mj_forward(model, data)
        basket, block = model.body("supply_basket").id, model.body("test_block").id
        relative = data.xpos[block] - data.xpos[basket]
        assert abs(relative[0]) < 0.1 and abs(relative[1]) < 0.08 and 0.01 < relative[2] < 0.06
        block_geom, floor = (
            model.geom("test_block_contact").id,
            model.geom("supply_basket_floor").id,
        )
        assert any(set(c.geom) == {block_geom, floor} for c in data.contact)
        assert np.isfinite(data.qpos).all() and not any(w.number for w in data.warning)
        assert not data.xfrc_applied.any() and not data.qfrc_applied.any()


if __name__ == "__main__":
    unittest.main()
