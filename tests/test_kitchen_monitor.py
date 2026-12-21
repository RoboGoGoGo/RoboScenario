"""Keep provisional attempts, controls, and both camera streams distinct."""

import json
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("roboassets")
pytest.importorskip("PIL.Image")

from PIL import Image

from roboscenario.kitchen.batch import name, plan


@pytest.fixture
def monitor(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from monitor_kitchen import Monitor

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


def test_monitor_launch_reuses_only_the_requested_run(monitor, monkeypatch, capsys):
    import monitor_kitchen as app

    status = monitor.snapshot()

    class Connection:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 8791)

        def request(self, method, path):
            assert (method, path) == ("GET", "/status")

        def getresponse(self):
            return self

        def read(self, limit):
            return json.dumps(status).encode()

        def close(self):
            pass

    Connection.status = 200
    monkeypatch.setattr(app, "HTTPConnection", Connection)
    app.background(monitor.root, 8791, None)
    assert "127.0.0.1:8791" in capsys.readouterr().out
    status["started"] += 1
    with pytest.raises(ValueError, match="occupied"):
        app.background(monitor.root, 8791, None)
