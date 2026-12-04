"""Persistent jobs and local HTTP boundaries; no simulator install in unit checks."""

import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from roboscenario.workspace import ACTIVE, Workspace


def wait_job(manager, identity):
    for _ in range(100):
        job = manager.get(identity)
        if job["status"] not in ACTIVE:
            return job
        time.sleep(0.03)
    raise AssertionError("Job did not finish")


def test_job_errors_are_saved_and_recovered(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("A useful simulator setup error")

    monkeypatch.setattr("roboscenario.workspace.ensure_simulator", broken)
    manager = Workspace(tmp_path)
    try:
        job = manager.submit({})
        result = wait_job(manager, job["id"])
        assert result["status"] == "error" and "useful" in result["message"]
        assert not (tmp_path / "environments").exists()
    finally:
        manager.close()
    reopened = Workspace(tmp_path)
    try:
        assert reopened.get(job["id"])["status"] == "error"
        with pytest.raises(KeyError):
            reopened.file(job["id"], "../../.server.lock")
        with pytest.raises(ValueError):
            Workspace(tmp_path)
    finally:
        reopened.close()


def test_stop_terminates_owned_child_and_preserves_log(tmp_path, monkeypatch):
    def waiting(workspace, *, checkout, run):
        run([sys.executable, "-c", "import time; print('started', flush=True); time.sleep(30)"])

    monkeypatch.setattr("roboscenario.workspace.ensure_simulator", waiting)
    manager = Workspace(tmp_path)
    try:
        job = manager.submit({})
        for _ in range(100):
            if job["id"] in manager.processes:
                break
            time.sleep(0.03)
        assert job["id"] in manager.processes
        with pytest.raises(ValueError, match="already active"):
            manager.submit({})
        manager.cancel(job["id"])
        result = wait_job(manager, job["id"])
        assert result["status"] == "cancelled"
        assert not manager.processes
        assert manager.file(job["id"], "run.log").exists()
    finally:
        manager.close()


def test_restart_marks_active_job_interrupted(tmp_path):
    folder = tmp_path / "jobs" / ("a" * 32)
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(
        json.dumps({"id": "a" * 32, "status": "running", "created_at": 1})
    )
    manager = Workspace(tmp_path)
    try:
        assert manager.get("a" * 32)["status"] == "interrupted"
    finally:
        manager.close()


@pytest.mark.parametrize(
    "value",
    [
        {"train_count": 0},
        {"validation_count": True},
        {"train_count": 129},
        {"camera_size": 4096},
        {"unknown": 1},
    ],
)
def test_invalid_browser_jobs_do_not_create_attempts(tmp_path, value):
    manager = Workspace(tmp_path)
    try:
        with pytest.raises(ValueError):
            manager.submit(value)
        assert not manager.list()
    finally:
        manager.close()


def test_local_http_page_and_request_origin(tmp_path):
    import uvicorn

    from roboscenario.web import create_app, running_workspace

    app = create_app(tmp_path)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
    worker.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.03)
        assert server.started
        assert running_workspace(port) == str(tmp_path)
        with urllib.request.urlopen(base) as response:
            assert "Generate episodes" in response.read().decode()
        request = urllib.request.Request(
            base + "/api/runs",
            method="POST",
            data=b"{}",
            headers={"Origin": "https://external.example", "Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        assert error.value.code == 403
        request = urllib.request.Request(
            base + "/api/runs",
            method="POST",
            data=b'{"train_count":0}',
            headers={"Origin": base, "Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        assert error.value.code == 400
        assert not app.state.jobs.list()
    finally:
        server.should_exit = True
        worker.join(10)
        listener.close()
    assert not worker.is_alive()
