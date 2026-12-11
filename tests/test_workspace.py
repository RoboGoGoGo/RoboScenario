"""Persistent jobs and local HTTP boundaries; no simulator install in unit checks."""

import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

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


@pytest.mark.parametrize(
    "exit_code,receipt,expected_status,message",
    [
        (0, {"physics_passed": True, "rendering": {"status": "complete"}}, "complete", "passed"),
        (
            2,
            {"physics_passed": True, "rendering": {"status": "failed"}},
            "complete",
            "camera rendering failed",
        ),
        (1, {"physics_passed": False, "rendering": {"status": "failed"}}, "error", "exit 1"),
        (2, None, "error", "did not return"),
    ],
)
def test_kitchen_job_separates_physics_and_render_status(
    tmp_path, monkeypatch, exit_code, receipt, expected_status, message
):
    launcher = tmp_path / "stock.sh"
    write_receipt = ""
    if receipt is not None:
        write_receipt = f"""mkdir "$5"
printf '%s\\n' '{json.dumps(receipt)}' > "$5/summary.json"
"""
    launcher.write_text(f"{write_receipt}exit {exit_code}\n")
    monkeypatch.setattr("roboscenario.kitchen_web.kitchen_manifest", lambda *_: {"seeds": [1181]})
    monkeypatch.setattr("roboscenario.kitchen_web.kitchen_runner", lambda *_: launcher)
    manager = Workspace(tmp_path / "workspace")
    try:
        job = manager.submit_kitchen(1181)
        result = wait_job(manager, job["id"])
        assert result["status"] == expected_status
        assert message in result["message"]
        assert result.get("summary") == receipt
    finally:
        manager.close()


def test_failed_live_render_preserves_saved_view_and_exposes_scene_report(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roboscenario.kitchen import digest
    from roboscenario.web import create_app

    source = Path(__file__).resolve().parents[1] / "examples/kitchen-cedar-and-sage.json"
    manifest = json.loads(source.read_text())
    checkout = tmp_path / "checkout"
    (checkout / "examples").mkdir(parents=True)
    (checkout / "examples" / source.name).write_text(source.read_text())
    saved = checkout / "runs/kitchen-showcase"
    saved.mkdir(parents=True)
    (saved / "summary.json").write_text(json.dumps({"manifest_sha256": digest(manifest)}))
    (saved / "room-overview.png").write_bytes(b"saved preview")
    launcher = tmp_path / "stock.sh"
    launcher.write_text(
        """mkdir "$5"
echo partial > "$5/room-overview.png"
echo '{"physics_passed":true,"rendering":{"status":"failed"}}' > "$5/summary.json"
exit 2
"""
    )
    monkeypatch.setattr("roboscenario.kitchen_web.kitchen_runner", lambda *_: launcher)
    # This checkout intentionally contains only the kitchen fixture. Household
    # releases installed in the developer's source tree are unrelated to it.
    from roboscenario import bedroom_pbr_release, laundry_pbr_release, living_pbr_release

    for release in (bedroom_pbr_release, laundry_pbr_release, living_pbr_release):
        monkeypatch.setattr(release, "RELEASE", checkout / "missing-household-release.json")
    app = create_app(tmp_path / "workspace", checkout=checkout)
    with TestClient(app) as client:
        response = client.post("/api/kitchen/checks", json={"seed": 1181})
        assert response.status_code == 202, response.text
        job = wait_job(app.state.jobs, response.json()["id"])
        scene = client.get("/api/kitchen").json()
        assert scene["latest"]["id"] == job["id"]
        href = next(view["image"] for view in scene["views"] if view["id"] == "room-overview")
        assert client.get(href).content == b"saved preview"
        assert client.get(f"/api/kitchen/checks/{job['id']}/views/room-overview").status_code == 404
        report = client.get(f"/api/runs/{job['id']}/files/summary.json")
        assert report.status_code == 200
        assert report.json() == job["summary"]


def test_live_kitchen_reports_a_renderer_failure_and_releases_the_session(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    launcher = tmp_path / "stock.sh"
    launcher.write_text(
        """printf '%s\n' '{"unavailable":"No working kitchen renderer."}'
exit 2
"""
    )
    monkeypatch.setattr("roboscenario.kitchen_live.kitchen_manifest", lambda *_: {"seeds": [1181]})
    monkeypatch.setattr("roboscenario.kitchen_live.kitchen_runner", lambda *_: launcher)
    app = create_app(tmp_path / "workspace")
    with TestClient(app) as client:
        for _ in range(2):
            response = client.post("/api/kitchen/interaction", json={"seed": 1181})
            assert response.status_code == 503
            assert response.json()["detail"] == "No working kitchen renderer."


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
            home = response.read().decode()
            assert "Explore scenes" in home
            assert 'href="/kitchen"' in home
            assert "Generate episodes" not in home
        with urllib.request.urlopen(base + "/lab") as response:
            assert "Generate episodes" in response.read().decode()
        with urllib.request.urlopen(base + "/?run=saved%2Brun") as response:
            assert response.url == base + "/lab?run=saved%2Brun"
            assert "Generate episodes" in response.read().decode()
        for endpoint, data, status in [
            ("/api/kitchen/interaction", b'{"seed":1181}', 400),  # No native checkout.
            ("/api/kitchen/interaction", b'{"seed":1181,"object":"lemon"}', 400),
            ("/api/kitchen/interaction/expired", b'{"fraction":0.4}', 404),
            ("/api/kitchen/interaction/expired", b'{"fraction":1.4}', 400),
            ("/api/kitchen/interaction/expired", b'{"action":"pick"}', 404),
            ("/api/kitchen/interaction/expired", b'{"point":[0.5,1.2]}', 400),
        ]:
            interaction = urllib.request.Request(
                base + endpoint,
                method="POST",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with pytest.raises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(interaction)
            assert failure.value.code == status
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
