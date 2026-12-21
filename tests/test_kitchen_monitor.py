"""Keep provisional attempts, controls, and both camera streams distinct."""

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
