import json

import numpy as np
import pytest

from roboscenario import sensor_capture
from roboscenario.mobile_trials import collect
from roboscenario.sensor_demo import render


def test_demo_from_trajectory(tmp_path, monkeypatch):
    rg = pytest.importorskip("robographics")
    profiles = pytest.importorskip("robographics.profiles")
    policy, demo = [], []

    class Fake:
        def __init__(self, width, height, **opts):
            self.shape = height, width
            self.quality = opts["quality"]

        def render_batch(self, scene, cameras):
            assert self.quality == "training"
            if self.shape == (64, 96):
                policy.append(rg.WorldBatch([scene]).transforms())
            size = (len(cameras), *self.shape)
            return rg.Frame(
                np.zeros((*size, 3), np.uint8),
                np.ones(size, np.float32),
                np.zeros(size, np.uint32),
                np.zeros((*size, 3), np.float32),
            )

        def render_worlds(self, worlds, camera, *, transforms, rgb_only):
            assert self.quality == "studio" and rgb_only
            demo.append(transforms.copy())
            return np.zeros((1, *self.shape, 3), np.uint8)

    monkeypatch.setattr(rg, "Renderer", Fake)
    monkeypatch.setattr(profiles, "Renderer", Fake)
    source, dest = tmp_path / "source", tmp_path / "sensors" / "capture"
    collect(source, room="robot_cafe", steps=5)
    sensor_capture.capture(
        source,
        dest,
        control_hz=20,
        rate=10,
        room_camera=True,
        policy_size=(96, 64),
        policy_sizes={"room": [128, 80]},
    )
    before = (dest / "manifest.json").read_bytes()
    trial = json.loads(before)["trials"][0]
    with np.load(dest / "observations/000/000000.npz") as obs:
        assert obs["tray_rgb"].shape == (64, 96, 3)
        assert obs["room_depth_m"].shape == (80, 128)
        assert "lidar_range_m" in obs
    assert trial["frames"][0]["sensors"]["tray"]["calibration"]["width"] == 96
    # No source or simulation calls allowed when a new demo is requested.
    source.rename(tmp_path / "moved")
    monkeypatch.setattr(sensor_capture, "recordings", lambda *a: pytest.fail("replayed physics"))
    result = render(dest, demo_rate=15, demo_size=(192, 128), trial=0, views=["tray"], samples=1)
    assert (dest / "manifest.json").read_bytes() == before
    doc = json.loads((dest / "demo/studio/manifest.json").read_bytes())
    ticks = [f["tick"] for f in doc["trials"]["0"]["frames"]]
    assert ticks == [0, 1, 2, 3, 4, 5] and result["frames"] == 6
    for n, frame in enumerate(trial["frames"]):
        np.testing.assert_array_equal(policy[n], demo[ticks.index(frame["tick"])])
    assert not np.array_equal(demo[0], demo[-1])
    with pytest.raises(ValueError, match="fresh"):
        render(dest)
    (dest / "trajectory/000.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        render(dest, name="new", trial=0)
