import json

import numpy as np
import pytest

from roboscenario import sensor_capture
from roboscenario.mobile_trials import collect
from roboscenario.sensor_demo import render
from roboscenario.sensor_review import SensorReview


def test_kitchen_applies_full_reset_before_selective_updates():
    from types import SimpleNamespace

    pytest.importorskip("roboassets")
    from roboscenario.sensor_sources import KitchenArm

    source = object.__new__(KitchenArm)
    source.world = object()
    source._initialized_view = None
    source._animated = {"mobile_panda", "sink", "cup", "water"}
    calls = []
    view = SimpleNamespace(
        update=lambda world, state: calls.append(("full", world, state)),
        update_placements=lambda world, names, state: calls.append((names, world, state)),
    )
    older = SimpleNamespace(update=view.update)
    for tick, target in enumerate((view, view, older, older, view)):
        source._update_visuals(target, tick)
    assert calls == [
        (selection, source.world, tick)
        for tick, selection in enumerate(("full", source._animated, "full", "full", "full"))
    ]


def test_overscan_preserves_off_axis_rays_and_pixel_alignment():
    rg = pytest.importorskip("robographics")

    class RayRenderer:
        def render(self, scene, lenses):
            frames = {}
            for name, cal in lenses.items():
                y, x = np.indices((cal["height"], cal["width"]))
                k = np.asarray(cal["K"])
                u, v = x - k[0, 2], y - k[1, 2]
                rays = np.stack([u / k[0, 0], v / k[1, 1], np.ones_like(u)], axis=-1)
                frames[name] = rg.Frame(rays, np.hypot(u, v) + 1, u - v, -rays)
            return frames

    lenses = {
        "wrist": dict(width=11, height=9, K=[[5, 0, 4.25], [0, 6, 2.75], [0, 0, 1]]),
        "onboard": dict(width=12, height=8, K=[[8, 0, 5.5], [0, 8, 3.5], [0, 0, 1]]),
    }
    before = json.dumps(lenses)
    renderer = RayRenderer()
    expected = renderer.render(None, lenses)
    actual = sensor_capture.render_views(renderer, None, lenses, overscan_px=64)
    assert json.dumps(lenses) == before
    assert actual.keys() == expected.keys()
    for name in actual:
        for channel, reference in zip(actual[name], expected[name], strict=True):
            np.testing.assert_array_equal(channel, reference)


@pytest.mark.parametrize(
    "distance,threshold,passes", [(np.nan, 0, 2), (0.001, 0.01, 2), (0.001, 0, 1), (0.01, 0.01, 1)]
)
def test_missing_depth_retries_only_the_affected_lens_at_the_original_rays(
    distance, threshold, passes
):
    rg = pytest.importorskip("robographics")
    calls = []

    class Raster:
        def render(self, scene, lenses):
            calls.append(list(lenses))
            frames = {}
            for name, cal in lenses.items():
                y, x = np.indices((cal["height"], cal["width"]))
                k = np.array(cal["K"])
                rays = np.stack(
                    ((x - k[0, 2]) / k[0, 0], (y - k[1, 2]) / k[1, 1], np.ones_like(x)), -1
                )
                depth = np.ones(x.shape)
                labels = np.full(x.shape, len(calls))
                if len(calls) == 1:
                    depth[4, 5] = distance
                    if name == "onboard":
                        labels[4, 5] = 0
                frames[name] = rg.Frame(rays, depth, labels, -rays)
            return frames

    cal = dict(width=9, height=7, K=[[5, 0, 4.25], [0, 6, 2.75], [0, 0, 1]])
    lenses = {"wrist": cal, "onboard": cal}
    frames = sensor_capture.render_views(
        Raster(), None, lenses, overscan_px=2, min_depth_m=threshold
    )
    assert calls == [["wrist", "onboard"], ["wrist"]][:passes]
    np.testing.assert_equal(frames["onboard"].depth[2, 3], distance)
    if passes == 1:
        assert frames["wrist"].depth[2, 3] == distance
        return
    assert np.all(frames["wrist"].depth == 1)
    assert np.all(frames["wrist"].instance == 2)
    np.testing.assert_allclose(frames["wrist"].rgb, frames["onboard"].rgb)
    np.testing.assert_allclose(frames["wrist"].normal, frames["onboard"].normal)


@pytest.mark.parametrize("overscan", [0, 8])
def test_demo_from_trajectory(tmp_path, monkeypatch, overscan):
    rg = pytest.importorskip("robographics")
    profiles = pytest.importorskip("robographics.profiles")
    policy, demo = [], []

    class Fake:
        def __init__(self, width, height, **opts):
            self.shape = height, width
            self.quality = opts["quality"]

        def render_batch(self, scene, cameras):
            assert self.quality == "training"
            if self.shape == (64 + 2 * overscan, 96 + 2 * overscan):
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
        overscan_px=overscan,
    )
    before = (dest / "manifest.json").read_bytes()
    config = json.loads(before)["config"]
    assert config.get("overscan_px", 0) == overscan
    assert ("overscan_px" in config) == bool(overscan)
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
    review = SensorReview(tmp_path)
    (entry,) = review.catalog()
    (track,) = entry["trials"][0]["demos"]
    assert track["matched"] == [0, 2, 4, 5]
    assert "demos" not in entry["trials"][1]
    path = f"/api/sensors/{track['id']}/0/3/0.png"
    image = dest / "demo/studio/000/000003-0.png"
    assert review.request(path) == image.read_bytes()
    image.write_bytes(b"bad")
    with pytest.raises(ValueError, match="unavailable"):
        review.request(path)
    header = dest / "demo/studio/manifest.json"
    for bad in (
        {"capture_sha256": "0" * 64},
        {"trials": {"0": dict(doc["trials"]["0"], frames=[])}},
    ):
        header.write_text(json.dumps({**doc, **bad}))
        assert "demos" not in review.catalog()[0]["trials"][0]
        with pytest.raises(ValueError):
            review.request(path)
    with pytest.raises(ValueError, match="fresh"):
        render(dest)
    (dest / "trajectory/000.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        render(dest, name="new", trial=0)


@pytest.mark.parametrize("existing", [False, True])
def test_nonvisual_comparison_preserves_policy(tmp_path, monkeypatch, existing):
    profiles = pytest.importorskip("robographics.profiles")

    class Preview:
        def __init__(self, size, samples):
            self.size = size

        def render(self, world, pose, cal):
            return np.zeros((self.size[1], self.size[0], 3), np.uint8)

    monkeypatch.setattr(profiles, "DemoRenderer", Preview)
    source, dest = tmp_path / "source", tmp_path / "sensors" / "vacuum"
    collect(source, room="vacuum_apartment", steps=3)
    args = ["capture", str(source), str(dest), "--select", "lidar", "--control-hz", "20"]
    if existing:
        assert sensor_capture.main(args) == 0
        before = (dest / "manifest.json").read_bytes()
        assert sensor_capture.main(["prepare", str(source), str(dest)]) == 0
        assert sensor_capture.main(["render", str(dest), "--demo-size", "64x48"]) == 0
        assert before == (dest / "manifest.json").read_bytes()
    else:
        assert sensor_capture.main([*args, "--profile", "compare", "--demo-size", "64x48"]) == 0
    assert sensor_capture.audit(source, dest)["verified"]
    review = SensorReview(tmp_path)
    (item,) = review.catalog()
    assert len(item["trials"]) == 4
    for index, t in enumerate(item["trials"]):
        (track,) = t["demos"]
        assert track["external"] and track["views"] == ["overview"]
        assert track["matched"] == [0, 2, 3]
        obs = review.frame(item["id"], index, 0)
        assert not obs["cameras"] and set(obs["scans"]) == {"lidar"}
    assert not item["trials"][-1]["passed"]


def test_recover_legacy_cameras(tmp_path, monkeypatch):
    from roboscenario.sensor_motion import prepare

    rg = pytest.importorskip("robographics")

    class Fake:
        def __init__(self, w, h, **kwargs):
            self.shape = h, w

        def render_batch(self, scene, cameras):
            shape = (len(cameras), *self.shape)
            return rg.Frame(
                np.zeros((*shape, 3), np.uint8),
                np.ones(shape, np.float32),
                np.zeros(shape, np.uint32),
                np.zeros((*shape, 3), np.float32),
            )

    monkeypatch.setattr(rg, "Renderer", Fake)
    source, dest = tmp_path / "source", tmp_path / "old"
    collect(source, room="robot_cafe", steps=2)
    sensor_capture.capture(source, dest, control_hz=20, room_camera=True, _legacy=True)
    header = dest / "manifest.json"
    doc = json.loads(header.read_bytes())
    with pytest.raises(ValueError, match="digest"):
        prepare(source, dest, archive=header)
    cal = doc["trials"][0]["frames"][0]["sensors"]["tray"]["calibration"]
    pos = cal["camera_to_world_cv"][0][3]
    cal["camera_to_world_cv"][0][3] = pos + 0.1
    header.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="pose differs"):
        prepare(source, dest)
    assert not (dest / "motion").exists()
    cal["camera_to_world_cv"][0][3] = pos + 1e-15
    header.write_text(json.dumps(doc))
    assert prepare(source, dest)["trials"] == 4
    with np.load(dest / "motion/trajectory/000.npz") as arrays:
        names = json.loads(arrays["layout"].tobytes())["cameras"]
        assert set(names) == {"tray", "room"}
        assert arrays["cameras"][0, names.index("tray"), 0, 3] == pos + 1e-15
    header.write_bytes(header.read_bytes() + b" ")
    with pytest.raises(ValueError, match="different capture"):
        render(dest)


@pytest.mark.parametrize(
    "bad,background,fixable", [(15.5, False, True), (np.nan, True, True), (36.0, False, False)]
)
def test_enclosed_depth_range_retries_whole_views_and_keeps_genuine_gaps(bad, background, fixable):
    rg = pytest.importorskip("robographics")
    calls = []

    class Raster:
        def render(self, scene, lenses):
            calls.append(list(lenses))
            result = {}
            for key, lens in lenses.items():
                shape = (lens["height"], lens["width"])
                n = len(calls)
                plane = np.ones(shape)
                labels = np.full(shape, n)
                if key == "wrist" and (n == 1 or not fixable):
                    y, x = (v // 2 for v in shape)
                    plane[y, x] = bad
                    if background:
                        labels[y, x] = 0
                color = np.full((*shape, 3), n)
                result[key] = rg.Frame(color, plane, labels, -color)
            return result

    lens = dict(width=9, height=7, K=[[5, 0, 4], [0, 6, 3], [0, 0, 1]])
    frames = sensor_capture.render_views(
        Raster(),
        None,
        dict(wrist=lens, onboard=lens),
        overscan_px=2,
        min_depth_m=0.01,
        max_depth_m=10,
    )
    assert calls[0] == ["wrist", "onboard"]
    assert calls[1:] == [["wrist"]] * (1 if fixable else 4)
    assert (frames["onboard"].rgb == 1).all()
    wrist = frames["wrist"]
    assert (wrist.rgb == (2 if fixable else 1)).all()
    np.testing.assert_array_equal(wrist.normal, -wrist.rgb)
    np.testing.assert_array_equal(wrist.instance, wrist.rgb[..., 0])
    assert wrist.depth[3, 4] == (1 if fixable else bad)


@pytest.mark.parametrize("limit", [-1, 0.01, np.nan, np.inf, True])
def test_invalid_depth_range_rejected_before_recording(tmp_path, limit):
    with pytest.raises(ValueError, match="depth limit"):
        sensor_capture.capture(
            tmp_path, tmp_path / "run", overscan_px=64, min_depth_m=0.01, max_depth_m=limit
        )
