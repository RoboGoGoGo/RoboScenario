import base64
import json
import zlib
from hashlib import sha256

import numpy as np
import pytest

from roboscenario.sensor_review import SensorReview


def recording(folder, *, legacy=False):
    path = folder / "observations/000/000000.npz"
    path.parent.mkdir(parents=True)
    rgb = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
    depth = np.array([[1.0, 0.5, 2.0], [np.nan, 3.0, 4.0]], dtype=np.float32)
    np.savez_compressed(
        path,
        wrist_rgb=rgb,
        wrist_depth_m=depth,
        laser_range_m=np.array([1.0, np.inf]) if legacy else np.array([[1.0, np.inf], [0.5, 1.5]]),
        imu_gyro_rad_s=[1.0, 2.0, 3.0],
        previous_action=[[123]],
        wrist_instance=[[5]],
    )
    mount = {"beams": 2, "max_range_m": 10}
    if not legacy:
        mount["elevations_deg"] = [-10, 10]
    entry = {
        "time_s": 0,
        "tick": 0,
        "file": "000/000000.npz",
        "sensors": {"laser": {}, "wrist": {}},
        "observation_sha256": sha256(path.read_bytes()).hexdigest(),
    }
    trial = {
        "robot": "lab_arm",
        "instruction": "Hold",
        "outcome": {"passed": False, "failure": "slip"},
        "mounts": {"laser": mount},
        "frames": [entry],
    }
    doc = {
        "format": "roboscenario.sensors/1" if legacy else "roboscenario.sensors/2",
        "trials": [trial],
    }
    (folder / "manifest.json").write_text(json.dumps(doc))
    return path, rgb, depth


@pytest.mark.parametrize("legacy", [False, True])
def test_frame_roundtrip_and_capture_scope(tmp_path, legacy):
    folder = tmp_path / "runs/group/trial"
    _, rgb, depth = recording(folder, legacy=legacy)
    review = SensorReview(tmp_path / "runs/workspace", tmp_path)
    assert SensorReview(tmp_path / "custom", tmp_path).catalog() == []
    (summary,) = review.request("/api/sensors")
    assert summary["name"] == "group/trial" and not summary["trials"][0]["passed"]
    frame = review.request(f"/api/sensors/{summary['id']}/0/0")
    json.dumps(frame, allow_nan=False)
    camera = frame["cameras"]["wrist"]
    for key, expected in (("rgb", rgb), ("depth", depth)):
        buf = zlib.decompress(base64.b64decode(camera[key]))
        np.testing.assert_array_equal(np.frombuffer(buf, dtype=expected.dtype), expected.ravel())
    laser = frame["scans"]["laser"]
    assert laser["angles"] == ([0] if legacy else [-10, 10])
    assert laser["ranges"][0] == [1, None]
    assert frame["signals"] == {"imu_gyro_rad_s": [1, 2, 3]}


@pytest.mark.parametrize(("policy", "context"), [("front", "onboard"), ("onboard", "front")])
def test_kitchen_review_keeps_the_recorded_camera_pair(tmp_path, policy, context):
    folder = tmp_path / "sensors/pickup"
    recording(folder)
    source = folder / "manifest.json"
    capture = json.loads(source.read_bytes())
    trial = capture["trials"][0]
    trial["control_hz"] = 250
    trial["frames"][0]["sensors"] = {k: {"calibration": {}} for k in (policy, "wrist")}
    source.write_text(json.dumps(capture))

    views = ["room", "onboard", "front", "wrist"]
    track = dict(
        cameras={k: dict(width=1920, height=1080) for k in views},
        inspection=["room", context],
        frames=[dict(tick=0, sha256=["a" * 64] * 4)],
    )
    demo = dict(
        format="roboscenario.demo/1",
        capture_sha256=sha256(source.read_bytes()).hexdigest(),
        trials={"0": track},
    )
    path = folder / "demo/kitchen/manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(demo))
    review = SensorReview(tmp_path)
    row = review.catalog()[0]["trials"][0]
    assert row["sensors"] == [policy, "wrist"]
    assert row["demos"][0]["views"] == views
    assert row["demos"][0]["inspection"] == ["room", context]

    # A mislabeled HD track must not hide or reclassify the policy observations.
    track["inspection"] = ["room", policy]
    path.write_text(json.dumps(demo))
    row = review.catalog()[0]["trials"][0]
    assert "demos" not in row and row["sensors"] == [policy, "wrist"]


def test_only_indexed_hash_checked_observations(tmp_path):
    folder = tmp_path / "sensors/example"
    path, _, _ = recording(folder)
    review = SensorReview(tmp_path)
    (summary,) = review.catalog()
    url = "/api/sensors/" + summary["id"]
    for key in (
        "/api/sensors/../../manifest.json",
        url + "/0/1",
        url + "/-1/0",
        url + "/0/0/extra",
    ):
        with pytest.raises(ValueError):
            review.request(key)
    moved = tmp_path / "outside.npz"
    path.rename(moved)
    path.symlink_to(moved)
    with pytest.raises(ValueError):
        review.request(url + "/0/0")
    path.unlink()
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        review.request(url + "/0/0")
    manifest = folder / "manifest.json"
    manifest.write_text(manifest.read_text().replace("000/000000.npz", "../outside.npz"))
    assert review.catalog() == []


def test_browser_routes(tmp_path):
    from http.client import HTTPConnection
    from threading import Thread

    from roboscenario.viewer import make_server

    recording(tmp_path / "sensors/capture")
    with make_server(0, tmp_path) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def get(path, host=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request("GET", path, headers={"Host": host} if host else {})
                response = connection.getresponse()
                return response.status, response.read()
            finally:
                connection.close()

        try:
            assert b'id="shuffle"' in get("/")[1]
            for page in ("/sensors", "/sensors.js", "/sensors.css"):
                assert get(page)[0] == 200
            assert get("/api/sensors", "other.example")[0] == 404
            (capture,) = json.loads(get("/api/sensors")[1])
            url = f"/api/sensors/{capture['id']}/0/0"
            assert json.loads(get(url)[1])["scans"]["laser"]["angles"] == [-10, 10]
            assert get(url + "/extra")[0] == 404
        finally:
            server.shutdown()
            thread.join()
