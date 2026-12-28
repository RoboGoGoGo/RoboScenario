"""Check the native viewer and its local process lifecycle."""

import json
import os
import socket
import subprocess
import sys
import time

import pytest


def test_cli_setup_does_not_start_server_or_create_workspace(tmp_path, capsys):
    from roboscenario.__main__ import main

    assert main(["--workspace", str(tmp_path / "absent"), "--check"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert "8766" in summary["url"] and summary["scene"] == "home_kitchen"
    assert summary["scenes"] == 1 and summary["tasks"] == 306
    assert not (tmp_path / "absent").exists()


def test_background_lifecycle_returns_reuses_and_stops(tmp_path):
    from http.client import HTTPConnection

    from roboscenario.viewer import running_app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    workspace = tmp_path / "background"
    record = workspace / f"server-{port}.json"
    command = [
        sys.executable,
        "-m",
        "roboscenario",
        "--port",
        str(port),
        "--workspace",
        str(workspace),
        "--no-browser",
    ]

    def call(mode):
        return subprocess.run([*command, mode], capture_output=True, text=True, timeout=45)

    try:
        first = call("--background")
        assert first.returncode == 0, first.stderr
        assert "started in the background" in first.stdout
        managed = json.loads(record.read_text())
        assert os.getsid(managed["pid"]) == managed["pid"]
        app = running_app(port)
        assert app is not None and app["server_instance"] == managed["instance"]

        url = f"http://127.0.0.1:{port}"
        trial = {"scene": "robot_cafe", "task": "tray_service_robot.dock", "control": "reference"}

        def local_request(path, host, origin=None, data=trial):
            conn = HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                headers = {"Host": host}
                if origin:
                    headers.update({"Origin": origin, "Content-Type": "application/json"})
                    conn.request("POST", path, json.dumps(data).encode(), headers)
                else:
                    conn.request("GET", path, headers=headers)
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        alias = f"localhost:{port}"
        for route in (
            "/",
            "/?scene=robot_cafe",
            "/api/app",
            "/workspace.css",
            "/workspace.js",
            "/stage.js",
            "/monitor.html",
            "/monitor.js",
            "/api/batches",
            "/sensors",
            "/sensors.css",
            "/sensors.js",
        ):
            assert local_request(route, alias)[0] == 200
        page = local_request("/", alias)[1]
        assert b"RoboScenario" in page and b"RoboPhysics" not in page and b"/physics" not in page
        assert b'data-view="vla"' in page and b'href="/vla"' not in page
        assert b'id="scene-page"' in page and b'id="batch-jump"' in page
        assert b'id="monitor-tab"' not in page and b'id="archives"' not in page
        assert b'id="history-scope"' in page
        assert local_request("/api/batches/unknown/status", alias)[0] == 404
        request_hd = {"batch": "0" * 64, "attempt": 1}
        assert local_request("/api/batches/render", alias, url, request_hd)[0] == 403
        assert local_request("/api/batches/render", alias, f"http://{alias}", request_hd)[0] == 400
        for retired in ("/vla", "/vla.css", "/vla.js", "/api/vla", "/api/vla/unknown"):
            assert local_request(retired, alias)[0] == 404
        assert local_request("/api/sensors", alias, f"http://{alias}")[0] == 403
        assert local_request("/physics", alias)[0] == 404
        assert local_request("/run", alias, f"http://{alias}")[0] == 403
        assert local_request("/api/scenes/unknown", alias)[0] == 404
        assert local_request("/api/scenes/../../.git", alias)[0] == 404
        scenes = json.loads(local_request("/api/scenes", alias)[1])
        assert [(s["id"], s["tasks"]) for s in scenes] == [("home_kitchen", 306)]
        for old in ("galley_kitchen", "corner_kitchen", "scara_relays", "robot_cafe"):
            assert local_request("/api/scenes/" + old, alias)[0] == 404
            assert (
                local_request("/api/trials", alias, f"http://{alias}", {**trial, "scene": old})[0]
                == 400
            )
        assert local_request("/favicon.ico", alias)[0] == 204
        for data in (
            None,
            {},
            {**trial, "filename": "x"},
            {**trial, "scene": "x" * 5000},
            {**trial, "control": "?"},
        ):
            assert local_request("/api/trials", alias, f"http://{alias}", data)[0] == 400
        assert local_request("/api/trials", alias, url)[0] == 403
        assert local_request("/api/trials", alias, "https://example.org")[0] == 403
        assert local_request("/", f"localhost:{port + 1}")[0] == 404
        assert local_request("/", f"example.org:{port}")[0] == 404
        assert local_request("/missing", alias)[0] == 404

        reused = call("--background")
        assert reused.returncode == 0 and "already running" in reused.stdout
        assert json.loads(record.read_text()) == managed

        stopped = call("--stop")
        assert stopped.returncode == 0, stopped.stderr
        for _ in range(50):
            if running_app(port) is None:
                break
            time.sleep(0.1)
        else:
            pytest.fail("The managed server kept listening after the stop command")
        assert (workspace / f"server-{port}.log").is_file()
    finally:
        if record.exists() and running_app(port) is not None:
            call("--stop")


def test_background_stop_does_not_signal_an_unrelated_process(tmp_path, monkeypatch):
    from roboscenario.server_control import stop_background

    port = 8766
    (tmp_path / f"server-{port}.json").write_text('{"pid": 923, "instance": "stale"}')
    monkeypatch.setattr(
        "roboscenario.server_control.running_app",
        lambda port: {
            "workspace": str(tmp_path),
            "server_pid": 923,
            "server_instance": "current",
        },
    )
    monkeypatch.setattr(
        "roboscenario.server_control.os.kill",
        lambda *args: pytest.fail("signaled a different instance"),
    )
    with pytest.raises(ValueError, match="No matching managed server"):
        stop_background(port=port, workspace=tmp_path)


def test_managed_environment_refreshes_once_per_pin_change(tmp_path, monkeypatch):
    import runpy
    from pathlib import Path
    from types import SimpleNamespace

    launch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))
    interpreter = launch["interpreter"]
    project = tmp_path / "pyproject.toml"
    python = tmp_path / "runs/launcher/assets/bin/python"
    python.parent.mkdir(parents=True)
    python.touch()
    installs = []

    def install(command, **options):
        work = Path(options["env"]["TMPDIR"])
        assert work == tmp_path / "runs/launcher/tmp" and work.is_dir()
        if command[2] == "venv":
            new = Path(command[-1]) / "bin/python"
            new.parent.mkdir(parents=True)
            new.touch()
        else:
            installs.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", install)
    selected = []
    for revision in ("a", "a", "b", "b", "a"):
        project.write_text(f'assets = ["roboassets @ git+https://example.org/assets@{revision}"]')
        selected.append(interpreter(tmp_path, "room"))
    assert selected[0] == selected[1] == selected[4] == str(python)
    assert selected[2] == selected[3] != str(python)
    assert len(installs) == 2
    assert all("--force-reinstall" in cmd and cmd[-1].endswith("[assets]") for cmd in installs)


def test_laser_only_profile_without_graphics(tmp_path):
    import runpy
    from pathlib import Path

    launcher = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))
    profile = launcher["sensor_profile"]
    assert profile(["list", "vacuum_robot"]) == "sensor-inventory"
    assert (
        profile(["capture", "raw", "out", "--select", "lidar", "--rate", "5"]) == "sensor-inventory"
    )
    assert profile(["capture", "raw", "out", "--select", "lidar", "--room-camera"]) == "sensors"
    (tmp_path / "manifest.json").write_text(json.dumps({"trials": [{"offsets_m": {}}]}))
    assert profile(["verify", "raw", str(tmp_path)]) == "sensor-inventory"
    assert (
        profile(["capture", "raw", "out", "--select", "lidar", "--profile", "compare"]) == "sensors"
    )
    assert profile(["prepare", "raw", "out"]) == "sensors"
    (tmp_path / "manifest.json").write_text(
        json.dumps({"trials": [{"offsets_m": {}, "trajectory_sha256": "x"}]})
    )
    assert profile(["verify", "raw", str(tmp_path)]) == "sensors"


def test_local_asset_archive_uses_exact_pin_and_excludes_studio(tmp_path):
    import runpy
    import tarfile
    from pathlib import Path

    launch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))
    assets = tmp_path / "roboassets"
    root = tmp_path / "roboscenario"
    root.mkdir()
    assets.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=assets, text=True).strip()

    git("init", "-q")
    for name in ("pyproject.toml", "README.md", "LICENSE", "LICENSE-CONTENT", "LICENSING.md"):
        (assets / name).touch()
    (assets / "src").mkdir()
    package = assets / "src/module.py"
    package.write_text("pinned")
    (assets / "studio").mkdir()
    (assets / "studio/preview.bin").touch()
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "pin")
    pin = git("rev-parse", "HEAD")
    package.write_text("local edits")

    def resolve(revision):
        (root / "pyproject.toml").write_text(
            '[project]\ndependencies = ["physics"]\n[project.optional-dependencies]\n'
            'asset-camera = ["roboassets[labels] @ git+https://github.com/RoboGoGoGo/'
            f'RoboAssets.git@{revision}", "graphics"]\n'
        )
        with (root / "build.log").open("w") as log:
            return launch["local_requirements"](root, "asset-camera", root, log)

    archive = root / f"roboassets-{pin}.tar.gz"
    assert resolve(pin) == ["physics", f"roboassets[labels] @ {archive.as_uri()}", "graphics"]
    with tarfile.open(archive) as tree:
        assert tree.extractfile("roboassets/src/module.py").read() == b"pinned"
        assert not any("studio" in name for name in tree.getnames())
    assert resolve("0" * 40) is None
    assert package.read_text() == "local edits"
