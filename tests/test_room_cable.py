"""Native room cable contact and manual pickup; no recordings or robot policy."""

import hashlib
import json
import os
import unittest
from xml.etree import ElementTree as ET


class CableAssetTests(unittest.TestCase):
    def test_native_recipe_and_connector_detail(self):
        from roboscenario.room_detail import ROOT

        folder = ROOT / "phone_cord"
        receipt = json.loads((folder / "manifest.json").read_text())
        data = (folder / "model.xml").read_bytes()
        assert hashlib.sha256(data).hexdigest() == receipt["files"]["model.xml"]
        assert receipt["segments"] == 80 and receipt["length_m"] == 0.5
        assert receipt["geometry_decimated"] is False
        tree = ET.fromstring(data)
        assert len(tree.findall(".//body")) == 81
        assert (
            tree.find(".//body[@name='phone_cord_B_last']/geom[@name='phone_cord_usb_shell']")
            is not None
        )
        for mesh in tree.findall("asset/mesh"):
            assert len(mesh.get("face").split()) // 3 >= 800


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_CABLE_TESTS") == "1", "requires native household runtime"
)
class NativeCableTests(unittest.TestCase):
    def test_contact_pick_side_pull_place_and_reset(self):
        import numpy as np

        from roboscenario.domestic import DomesticRoom

        room = DomesticRoom("bedroom", 5101)
        try:
            ids = [
                i
                for i in range(room.model.nbody)
                if room.model.body(i).name.startswith("phone_cord_B")
            ]
            assert len(ids) == 80
            phone = room.hands.bodies["bedroom-phone"]
            initial = room.data.xipos[phone].copy()
            assert all(room.hands._supported(b) for b in room.hands.bodies.values())
            room.hands.select("bedroom-phone")
            room.hands.pick()
            assert room.data.xipos[phone, 2] - initial[2] > 0.12
            assert not room.hands._supported(phone), (
                "Cable contact must not mark the held handset supported."
            )
            room.hands._move(room.data.xipos[phone] + [0.1, 0, 0.06], steps=350)
            assert np.ptp(room.data.xpos[ids, 2]) > 0.15
            lengths = np.linalg.norm(np.diff(room.data.xpos[ids], axis=0), axis=1)
            assert np.max(abs(lengths / 0.00625 - 1)) < 1e-4
            room.hands.release(place=True)
            assert room.hands.held is None and room.hands._supported(phone)
            assert np.isfinite(room.data.qpos).all()
            assert not any(w.number for w in room.data.warning)
            assert not room.data.xfrc_applied.any() and not room.data.qfrc_applied.any()
            room.reset(5113)
            assert np.allclose(room.data.xipos[phone], initial, atol=1e-6)
            assert np.isfinite(room.data.qpos).all()
        finally:
            room.close()


if __name__ == "__main__":
    unittest.main()
