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
        with urllib.request.urlopen(base + "/assets/design/base.css") as response:
            from importlib.resources import files

            assert response.read() == files("robogogogo").joinpath("design/base.css").read_bytes()
            assert response.headers.get_content_type() == "text/css"
        with urllib.request.urlopen(
            base + "/assets/design/fonts/dm-sans-latin-400-normal.woff2"
        ) as response:
            assert response.headers.get_content_type() == "font/woff2"
            assert response.read(4) == b"wOF2"
        assert not app.state.jobs.list()
    finally:
        server.should_exit = True
        worker.join(10)
        listener.close()
    assert not worker.is_alive()


def test_live_scene_snapshot_uses_shared_contract_and_preserves_completed_view(tmp_path):
    folder = tmp_path / "jobs" / ("b" * 32)
    folder.mkdir(parents=True)
    (folder / "job.json").write_text(
        json.dumps({"id": "b" * 32, "status": "complete", "created_at": 1})
    )
    manager = Workspace(tmp_path)
    try:
        assert manager.scene("b" * 32) is None
        packet = {"schema": "robogogogo-live-scene-v1", "phase": "preview", "images": {}}
        (folder / "scene.json").write_text(json.dumps(packet))
        assert manager.scene("b" * 32) == packet
        with pytest.raises(KeyError):
            manager.scene("../unknown")
        (folder / "scene.json").write_text(json.dumps({"schema": "unsupported"}))
        with pytest.raises(ValueError, match="Unsupported live scene"):
            manager.scene("b" * 32)
    finally:
        manager.close()


def test_preview_is_not_counted_as_dataset_generation(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("Stop before native setup in this unit check")

    monkeypatch.setattr("roboscenario.workspace.ensure_simulator", broken)
    manager = Workspace(tmp_path)
    try:
        job = manager.submit({"camera_size": 256}, preview=True)
        assert job["kind"] == "preview" and job["attempts"] == 0
        result = wait_job(manager, job["id"])
        assert result["status"] == "error"
        assert not (manager.runs / job["id"] / "data").exists()
    finally:
        manager.close()


def test_keyboard_shutdown_is_clean_and_listener_can_be_rebound(tmp_path, monkeypatch):
    from roboscenario.web import serve

    address = []

    def interrupted(server, *, sockets):
        address.append(sockets[0].getsockname())
        assert sockets[0].getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 1
        # The actual ASGI server finishes lifespan cleanup before propagating Ctrl+C.
        server.config.app.state.jobs.close()
        raise KeyboardInterrupt

    monkeypatch.setattr("uvicorn.Server.run", interrupted)
    assert serve(port=0, workspace=tmp_path, no_browser=True) == 0
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(address[0])
