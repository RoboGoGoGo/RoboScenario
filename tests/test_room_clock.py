"""Full source clock geometry, native hand motion and retained handset handling."""

import hashlib
import json
import os
import unittest


class ClockAssetTests(unittest.TestCase):
    def test_source_maps_and_original_moving_parts(self):
        from roboscenario.room_detail import ROOT
        from roboscenario.room_pbr import detail_surface_maps

        folder = ROOT / "alarm_clock_01"
        receipt = json.loads((folder / "manifest.json").read_text())
        assert receipt["license"] == "CC0-1.0"
        assert receipt["geometry_decimated"] is False
        assert sum(p["faces"] for p in receipt["parts"]) == 8985
        assert {p["source_node"] for p in receipt["parts"]} >= {
            "second_hand",
            "minute_hand",
            "houd_hand",
        }
        assert len(list(folder.glob("*.png"))) == 3  # Shared source atlas, full resolution.
        for name, digest in receipt["files"].items():
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
        identity = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()[:12]
        for index in range(5):
            normal, packed = detail_surface_maps(f"detail_alarm_clock_{identity}_visual_{index}")
            assert normal.name == "part-00-normal.png"
            assert packed.name == "part-00-metallic-roughness.png"
        assert detail_surface_maps("detail_alarm_clock_stale_visual_0") == (None, None)


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_CLOCK_TESTS") == "1", "requires native household runtime"
)
class NativeClockTests(unittest.TestCase):
    def test_rates_mass_handling_and_reset(self):
        import math

        import numpy as np

        from roboscenario.domestic import DomesticRoom
        from roboscenario.room_clock import HANDS

        room = DomesticRoom("bedroom", 5101)
        try:
            body = room.model.body("alarm-clock").id
            assert abs(room.model.body_subtreemass[body] - 0.22) < 1e-9
            joints = [
                room.model.joint("bedside_clock_" + name + "_joint").qposadr[0]
                for name, _ in HANDS.values()
            ]
            before = room.data.qpos[joints].copy()
            room.mj.mj_step(room.model, room.data, nstep=1000)
            expected = np.array([2 * math.pi / period for _, period in HANDS.values()]) * 2
            assert np.allclose(room.data.qpos[joints] - before, expected, atol=1e-5)
            assert not room.data.xfrc_applied.any() and not room.data.qfrc_applied.any()
            room.hands.select("alarm-clock")
            start = room.data.xipos[body, 2]
            room.hands.pick()
            assert room.data.xipos[body, 2] - start > 0.12
            room.hands.release(place=True)
            assert room.hands.held is None and room.hands._supported(body)
            assert np.isfinite(room.data.qpos).all() and not any(
                w.number for w in room.data.warning
            )
            room.reset(5113)
            assert np.allclose(room.data.qpos[joints], before, atol=1e-8)
            assert np.isfinite(room.data.qpos).all()
        finally:
            room.close()


if __name__ == "__main__":
    unittest.main()
