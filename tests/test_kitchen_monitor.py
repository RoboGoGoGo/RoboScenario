"""Keep provisional attempts, controls, and synchronized camera streams distinct."""

import json
from io import BytesIO

import numpy as np
import pytest

pytest.importorskip("roboassets")
pytest.importorskip("PIL.Image")

from PIL import Image

from roboscenario.kitchen.batch import name, plan
from roboscenario.kitchen.monitor import Batches, Monitor


@pytest.fixture
def monitor(tmp_path):
    (tmp_path / "plan.json").write_text(json.dumps(plan(12, 1, 1, 1)))
    return Monitor(tmp_path)


def write_attempt(monitor, i, passed):
    job = monitor.jobs[i]
    path = monitor.root / (".trial-" + name(job))
    (path / "source").mkdir(parents=True)
    outcome = dict(passed=passed, failure=None if passed else "no_grasped_lift", events={})
    source = dict(
        **job, robot="mobile_panda", steps=25, instruction="Lift the cortado mug.", outcome=outcome
    )
    (path / "source/manifest.json").write_text(json.dumps(source))
    return path


def test_monitor_sees_committed_attempts_and_paired_frames(monitor):
    path = write_attempt(monitor, 0, True)
    views = path / "sensors/observations/000"
    views.mkdir(parents=True)
    (path / "sensors/manifest.json").write_text("{}")
    for tick in (0, 25):
        front = np.full((160, 224, 3), tick, dtype=np.uint8)
        np.savez(views / f"{tick:06}.npz", front_rgb=front, wrist_rgb=front + 80)
    assert not monitor.snapshot()["rows"]
    path.rename(monitor.root / name(monitor.jobs[0]))
    (row,) = monitor.snapshot()["rows"]
    assert row["pairs"] == 1 and row["robot"] == "mobile_panda"
    sheet = Image.open(BytesIO(monitor.sheet(0)))
    for x, expected in [(10, 0), (234, 80), (458, 25), (682, 105)]:
        assert abs(sheet.getpixel((x, 10))[0] - expected) <= 1


def test_monitor_control_failure_and_final_errors(monitor):
    i = next(i for i, job in enumerate(monitor.jobs) if job["controller"] == "weak")
    path = write_attempt(monitor, i, False)
    path.rename(monitor.root / name(monitor.jobs[i]))
    (row,) = monitor.snapshot()["rows"]
    assert row["pairs"] == 0 and row["reason"] == "no_grasped_lift"
    with pytest.raises(ValueError, match="No recorded preview"):
        monitor.sheet(i)
    (monitor.root / "index.json").write_text(json.dumps({"attempts": [{"error": "camera failed"}]}))
    report = monitor.snapshot()
    assert report["stage"] == "collected"
    assert any(row.get("error") == "camera failed" for row in report["rows"])


def test_monitor_distinguishes_fridge_setups(tmp_path):
    for shelf in ("groceries", "fruit", "breakfast"):
        folder = tmp_path / shelf
        folder.mkdir()
        spec = plan(100, 1, 0, 0, refrigerated=True, shelf=shelf)
        (folder / "plan.json").write_text(json.dumps(spec))
    rows = Batches(tmp_path).catalog()
    assert len(rows) == 3
    assert all(r["stocked"] and r["name"] == r["shelf"] for r in rows)


def test_workspace_discovers_only_valid_batches(tmp_path):
    batches = Batches(tmp_path)
    assert batches.request("/api/batches") == []
    for folder in ["active", "other", ".trial", "obsolete", "partial"]:
        path = tmp_path / folder
        path.mkdir()
        spec = plan(7, 1, 0, 0)
        if folder == "obsolete":
            spec["format"] = "roboscenario.kitchen-plan/1"
        (path / "plan.json").write_text(json.dumps(spec) if folder != "partial" else "{")
    (tmp_path / "alias").symlink_to(tmp_path / "active")
    catalog = batches.request("/api/batches")
    assert all(b["rooms"] == ["home_kitchen"] for b in catalog)
    assert {b["name"] for b in catalog} == {"other", "active"}
    url = "/api/batches/" + next(b["id"] for b in catalog if b["name"] == "active")
    assert batches.request(url + "/status")["rows"] == []
    jobs = batches.request(url + "/jobs")
    assert jobs == plan(7, 1, 0, 0)["attempts"]
    attempt = write_attempt(Monitor(tmp_path / "active"), 3, False)
    attempt.rename(attempt.parent / name(jobs[3]))
    assert batches.request(url + "/status")["rows"][0]["reason"] == "no_grasped_lift"
    for path in ["/api/batches/../jobs", url + "/preview/3.jpg", url + "/preview/../../file"]:
        with pytest.raises(ValueError):
            batches.request(path)
    (tmp_path / "active").rename(tmp_path / ".removed")
    batches.catalog()
    with pytest.raises(ValueError):
        batches.request(url + "/status")


def test_legacy_mixed_batch_exposes_only_home_and_preserves_indices(tmp_path):
    from roboscenario.kitchen.batch import run

    batch = tmp_path / "mixed"
    batch.mkdir()
    old = plan(7, 2, 0, 1)
    del old["home_only"]
    for job in old["attempts"][8:]:
        job["room"] = "corner_kitchen"
    (batch / "plan.json").write_text(json.dumps(old))
    with pytest.raises(ValueError, match="read-only"):
        run(batch, old, 1)
    batches = Batches(tmp_path)
    (entry,) = batches.catalog()
    assert entry["rooms"] == ["home_kitchen"]
    url = "/api/batches/" + entry["id"]
    jobs = batches.request(url + "/jobs")
    assert jobs == old["attempts"][:8]
    path = write_attempt(Monitor(batch), 7, False)
    path.rename(batch / name(jobs[7]))
    (row,) = batches.request(url + "/status")["rows"]
    assert row["i"] == 7
    (batch / "index.json").write_text(
        json.dumps({"attempts": [dict(r, error="failed") for r in old["attempts"]]})
    )
    assert len(batches.request(url + "/status")["rows"]) == 8


def test_hd_views_follow_saved_motion_and_reject_changes(tmp_path, monkeypatch):
    from hashlib import sha256
    from types import SimpleNamespace

    from roboscenario.kitchen import review

    profiles = pytest.importorskip("robographics.profiles")
    batch = tmp_path / "kitchen"
    batch.mkdir()
    spec = plan(7, 1, 0, 0)
    (batch / "plan.json").write_text(json.dumps(spec))
    monitor = Monitor(batch)
    folder = batch / name(monitor.jobs[0])
    write_attempt(monitor, 0, True).rename(folder)
    sensors = folder / "sensors"
    sensors.mkdir()
    source = (folder / "source/manifest.json").read_bytes()
    front = review._lens(np.eye(4), (1, 1, 1), (0, 0, 0), 45)
    wrist = review._lens(np.eye(4), (1, 0, 1), (0, 0, 0), 70)
    frames = [
        dict(
            tick=i * 25,
            time_s=i / 10,
            sensors=dict(front={"calibration": front}, wrist={"calibration": wrist}),
        )
        for i in range(2)
    ]
    doc = dict(
        source_sha256=sha256(source).hexdigest(),
        trials=[dict(instance="arm", frames=frames, control_hz=250)],
    )
    header = sensors / "manifest.json"
    header.write_text(json.dumps(doc))
    before = header.read_bytes()
    cameras = np.array([[front["camera_to_world_cv"], wrist["camera_to_world_cv"]]] * 26)
    initial = np.eye(4)[None]
    moved = initial.copy()
    moved[0, 2, 3] += 0.12
    motion = dict(
        initial=initial, offsets=[0] * 26 + [1], indices=[0], changes=moved, cameras=cameras
    )
    world = SimpleNamespace(transforms=lambda: initial)
    plate = SimpleNamespace(name="mount_plate", center=[0, 0, 0])
    base = SimpleNamespace(name="arm", asset=SimpleNamespace(parts=[plate]), root=np.eye(4))
    monkeypatch.setattr(
        review, "load_trajectory", lambda *args: (world, [base], ["front", "wrist"], motion)
    )

    class Fake:
        def __init__(self, size, samples):
            assert size == (1920, 1080) and samples == 4

        def render(self, world, pose, lens):
            return np.full((4, 8, 3), round(pose[0, 2, 3] * 100), np.uint8)

    monkeypatch.setattr(profiles, "DemoRenderer", Fake)
    batches = Batches(tmp_path)
    (entry,) = batches.catalog()
    url = "/api/batches/" + entry["id"]
    assert not batches.request(url + "/status")["rows"][0]["hd"]
    with pytest.raises(ValueError):
        batches.render(entry["id"], -1)
    cameras[25, 0, 0, 3] += 1
    with pytest.raises(ValueError, match="pose"):
        batches.render(entry["id"], 0)
    assert not (folder / "hd").exists()
    cameras[25, 0] = front["camera_to_world_cv"]
    assert batches.render(entry["id"], 0)["frames"] == 2
    assert batches.request(url + "/status")["rows"][0]["hd"]
    assert header.read_bytes() == before
    start, end = review.metadata(folder)["frames"]
    assert start["cameras"]["room"] == end["cameras"]["room"]
    assert start["cameras"]["onboard"] != end["cameras"]["onboard"]
    for view in review.VIEWS:
        raw = batches.request(url + f"/hd/0/{view}/1.jpg")
        assert Image.open(BytesIO(raw)).getpixel((0, 0)) == (12, 12, 12)
    # The four quadrants must display the same tick in row-major camera order.
    manifest = folder / "hd/manifest.json"
    doc = json.loads(manifest.read_bytes())
    for i, camera in enumerate(("room", "onboard", "front", "wrist")):
        path = folder / f"hd/000025-{camera}.jpg"
        Image.new("RGB", review.SIZE, (50 * i,) * 3).save(path)
        doc["frames"][1]["sha256"][camera] = sha256(path.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(doc))
    grid = Image.open(BytesIO(batches.request(url + "/hd/0/grid/1.jpg")))
    assert grid.size == review.SIZE
    for i, xy in enumerate([(480, 270), (1440, 270), (480, 810), (1440, 810)]):
        assert abs(grid.getpixel(xy)[0] - 50 * i) <= 1
    with pytest.raises(ValueError, match="Unknown camera frame"):
        batches.request(url + "/hd/0/grid/2.jpg")
    (folder / "hd/000025-room.jpg").write_bytes(b"bad")
    with pytest.raises(ValueError, match="Changed"):
        batches.request(url + "/hd/0/room/1.jpg")
    with pytest.raises(ValueError, match="Changed"):
        batches.request(url + "/hd/0/grid/1.jpg")
    header.write_bytes(before + b" ")
    with pytest.raises(ValueError, match="Mismatched"):
        batches.request(url + "/hd/0/front/1.jpg")


def test_pending_phases_do_not_publish_provisional_attempts(monitor):
    key = name(monitor.jobs[0])
    path = monitor.root / (".trial-" + key + "-abc12345")
    path.mkdir()

    def check(phase):
        data = monitor.snapshot()
        assert data["rows"] == []
        (row,) = data["pending"]
        assert row["i"] == 0 and row["phase"] == phase

    check("simulation")
    (path / "sensors").mkdir()
    check("cameras")
    (path / "sensors/manifest.json").write_text("not yet verified")
    check("verification")
    with pytest.raises(ValueError):
        monitor.sheet(0)
    accepted = write_attempt(monitor, 0, False)
    accepted.rename(monitor.root / key)
    snapshot = monitor.snapshot()
    assert len(snapshot["rows"]) == 1 and not snapshot["pending"]
