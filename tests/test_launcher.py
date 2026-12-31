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
    from roboscenario.tasks import TASKS

    assert main(["--workspace", str(tmp_path / "absent"), "--check"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert "8766" in summary["url"] and summary["scene"] == "studio_alcove"
    assert summary["scenes"] == 30 and summary["tasks"] == len(TASKS)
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

        trial = {"seed": 103}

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
            "/?seed=103",
            "/api/app",
            "/workspace.css",
            "/workspace.js",
            "/stage.js",
            "/api/trials",
            "/sensors",
            "/sensors.css",
            "/sensors.js",
        ):
            assert local_request(route, alias)[0] == 200
        page = local_request("/", alias)[1]
        assert b"RoboScenario" in page and b"RoboPhysics" not in page and b"/physics" not in page
        assert b'data-view="vla"' in page and b'href="/vla"' not in page
        assert b'id="shuffle"' in page and b'id="rounds"' not in page
        assert b'id="action_mode"' in page and b'id="robot-action"' in page
        for retired in (
            "/api/tasks/shuffle/103",
            "/api/batches",
            "/monitor.html",
            "/api/scenes",
            "/api/diagnostics/home_kitchen",
        ):
            assert local_request(retired, alias)[0] == 404
        assert local_request("/favicon.ico", alias)[0] == 204
        for path in ("/api/sensors", "/api/tasks/run", "/api/tasks/record", "/api/trials/render"):
            assert local_request(path, alias, f"http://{alias}")[0] == 405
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


def test_checkout_uses_installed_mesh_packs_and_respects_explicit_paths(tmp_path):
    import runpy
    from pathlib import Path

    configure = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))[
        "local_asset_paths"
    ]
    root = tmp_path / "roboscenario"
    assets = tmp_path / "roboassets"
    imports = assets / "build/casa"
    (assets / "docs").mkdir(parents=True)
    (imports / "models").mkdir(parents=True)
    env = {}
    configure(root, env)
    assert "ROBOASSETS_PACKS" not in env
    assert "ROBOASSETS_ROBOCASA" not in env

    (assets / ".git").touch()
    configure(root, env)
    assert env["ROBOASSETS_PACKS"] == str(assets / "docs")
    assert "ROBOASSETS_ROBOCASA" not in env
    (imports / "index.json").write_text("[]")
    configure(root, env)
    assert env["ROBOASSETS_ROBOCASA"] == str(imports)
    for key in ("ROBOASSETS_PACKS", "ROBOASSETS_ROBOCASA"):
        env[key] = "another-location"
    configure(root, env)
    assert env["ROBOASSETS_PACKS"] == env["ROBOASSETS_ROBOCASA"] == "another-location"


@pytest.mark.parametrize(
    "command", [["task", "replay", "saved.zip"], ["task", "lift"], ["collect"]]
)
def test_task_replay_and_collection_share_model_directories(tmp_path, monkeypatch, command):
    import runpy
    from pathlib import Path

    path = Path(__file__).parents[1] / "scripts/launch.py"
    script = tmp_path / "roboscenario/scripts/launch.py"
    script.parent.mkdir(parents=True)
    script.write_bytes(path.read_bytes())
    assets = tmp_path / "roboassets"
    (assets / "docs").mkdir(parents=True)
    (assets / ".git").touch()
    models = assets / "build/casa"
    (models / "models").mkdir(parents=True)
    (models / "index.json").write_text("[]")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setenv("PYTHON", "test-interpreter")
    monkeypatch.delenv("ROBOASSETS_ROBOCASA", raising=False)
    monkeypatch.delenv("ROBOASSETS_PACKS", raising=False)
    monkeypatch.setattr(sys, "argv", [str(script), *command])
    seen = []
    monkeypatch.setattr(os, "execvp", lambda program, args: seen.append(dict(os.environ)))
    runpy.run_path(str(script), run_name="__main__")
    assert seen[0]["ROBOASSETS_ROBOCASA"] == str(models)
    assert seen[0]["ROBOASSETS_PACKS"] == str(assets / "docs")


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


def test_concurrent_viewer_and_collection_share_one_camera_install(tmp_path, monkeypatch):
    import fcntl
    import runpy
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from threading import Event
    from types import SimpleNamespace

    launch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    installing, second = Event(), Event()
    calls = []
    lock = fcntl.flock

    def contend(file, mode):
        if installing.is_set():
            second.set()
        return lock(file, mode)

    def install(command, **options):
        calls.append(command[2])
        if command[2] == "venv":
            installing.set()
            assert second.wait(5)
            python = Path(command[-1]) / "bin/python"
            python.parent.mkdir(parents=True)
            python.touch()
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(fcntl, "flock", contend)
    monkeypatch.setattr(subprocess, "run", install)
    with ThreadPoolExecutor(max_workers=2) as pool:
        viewer = pool.submit(launch["interpreter"], tmp_path, "workspace")
        assert installing.wait(5)
        collector = pool.submit(launch["interpreter"], tmp_path, "collect")
        assert viewer.result() == collector.result()
    assert calls == ["venv", "pip"]


def test_kitchen_upgrade_follows_commits_and_preserves_previous_environment(tmp_path, monkeypatch):
    import runpy
    import tarfile
    from pathlib import Path
    from types import SimpleNamespace

    from roboscenario.runtime import kitchen_revision

    launch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))
    root = tmp_path / "roboscenario"
    root.mkdir()
    assets = tmp_path / "roboassets"
    assert kitchen_revision(root, "a" * 40) == "a" * 40
    assets.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=assets, text=True).strip()

    def commit(contents):
        package.write_text(contents)
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", contents)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    for name in ("pyproject.toml", "README.md", "LICENSE", "LICENSE-CONTENT", "LICENSING.md"):
        (assets / name).touch()
    (assets / "src").mkdir()
    package = assets / "src/kitchen.py"
    pin = commit("first")
    (root / "pyproject.toml").write_text(
        "[project]\ndependencies = []\n[project.optional-dependencies]\n"
        'asset-camera = ["roboassets[labels] @ git+https://github.com/RoboGoGoGo/'
        f'RoboAssets.git@{pin}"]\n'
    )
    installed = []
    original = subprocess.run

    def install(command, **options):
        if command[0] == "git":
            return original(command, **options)
        if command[2] == "venv":
            python = Path(command[-1]) / "bin/python"
            python.parent.mkdir(parents=True)
            python.touch()
        elif "--no-deps" not in command:
            archive = command[-1].split("file://")[1]
            with tarfile.open(archive) as tree:
                installed.append(tree.extractfile("roboassets/src/kitchen.py").read())
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", install)
    first = launch["interpreter"](root, "collect")
    latest = commit("second")
    package.write_text("pending")
    assert kitchen_revision(root, pin) == latest
    assert kitchen_revision(root, "b" * 40) == "b" * 40
    second = launch["interpreter"](root, "collect")
    assert second != first and Path(first).is_file()
    assert launch["interpreter"](root, "versions") == second
    assert launch["interpreter"](root, "recordings") == second
    assert installed == [b"first", b"second"]


def test_replay_finds_both_original_packages_in_one_managed_environment(tmp_path):
    import runpy
    from pathlib import Path
    from zipfile import ZipFile

    select = runpy.run_path(str(Path(__file__).parents[1] / "scripts/launch.py"))[
        "replay_interpreter"
    ]
    cache = tmp_path / "runs/launcher"
    physics = "1" * 40
    assets = "2" * 40

    def recording(path, revision):
        packages = {"roboassets": {"commit": revision}, "robophysics": {"commit": physics}}
        with ZipFile(path, "w") as z:
            z.writestr("manifest.json", json.dumps({"runtime": packages}))
        return path

    def environment(folder, a, p):
        env = cache / folder
        exe = env / "bin/python"
        exe.parent.mkdir(parents=True)
        exe.touch()
        (env / ".roboscenario-installed").write_text("a" * 64)
        site = env / "lib/python3.12/site-packages"
        for package, revision in (("roboassets", a), ("robophysics", p)):
            dist = site / f"{package}-1.0.dist-info"
            dist.mkdir(parents=True)
            (dist / "direct_url.json").write_text(
                json.dumps({"url": f"file:///tmp/{package}-{revision}.tar.gz", "archive_info": {}})
            )
        return exe

    path = recording(tmp_path / "trial.zip", assets)
    assert select(tmp_path, path) is None and not cache.exists()
    environment("assets", assets, "3" * 40)
    environment("asset-camera", "4" * 40, physics)
    environment("assets-unmanaged", assets, physics)
    assert select(tmp_path, path) is None
    matching = environment("asset-camera-123456abcdef", assets, physics)
    assert select(tmp_path, path) == str(matching)
    saved = tmp_path / "runs/workspace/pickups/episodes" / ("c" * 32)
    saved.mkdir(parents=True)
    with ZipFile(path) as z:
        (saved / "summary.json").write_bytes(z.read("manifest.json"))
    assert select(tmp_path, saved.name) == select(tmp_path, saved) == str(matching)
    (saved / "summary.json").write_text("{}")
    assert select(tmp_path, saved.name) is None
    assert select(tmp_path, recording(tmp_path / "bad.zip", str(matching))) is None
    assert select(tmp_path, tmp_path / "missing.zip") is None
    (matching.parents[1] / ".roboscenario-installed").unlink()
    assert select(tmp_path, path) is None
