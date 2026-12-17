"""Runtime provisioning chooses source correctly without changing another environment."""

import json
import os
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from roboscenario.runtime import local_sources, package_source


def test_standalone_source_uses_public_dependency_pins(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    assert local_sources(tmp_path / "RoboScenario", cache) == ([], [])


def test_workspace_override_uses_explicit_public_sibling_sources(tmp_path):
    checkout = tmp_path / "roboscenario"
    cache = tmp_path / "cache"
    cache.mkdir()
    core = tmp_path / "robogogogo"
    sdk = core / "packages/robogogogo-sdk"
    sdk.mkdir(parents=True)
    for path in (core, sdk):
        (path / "pyproject.toml").write_text("[project]\n")
    flags, sources = local_sources(checkout, cache)
    assert sources == [core, sdk]
    assert flags == ["--overrides", str(cache / "local-packages.txt")]
    assert "file://" in (cache / "local-packages.txt").read_text()


def test_installed_git_source_preserves_exact_revision(monkeypatch):
    direct = {
        "url": "https://github.com/RoboGoGoGo/RoboScenario.git",
        "vcs_info": {"vcs": "git", "commit_id": "1234"},
    }
    monkeypatch.setattr(
        "roboscenario.runtime.importlib.metadata.distribution",
        lambda name: SimpleNamespace(read_text=lambda name: json.dumps(direct)),
    )
    assert package_source(None).endswith("RoboScenario.git@1234")


def test_cli_setup_does_not_start_server_or_create_workspace(tmp_path, capsys):
    from roboscenario.__main__ import main

    assert main(["--workspace", str(tmp_path / "absent"), "--check"]) == 0
    assert "8766" in capsys.readouterr().out
    assert not (tmp_path / "absent").exists()


def test_shared_asset_edits_invalidate_local_dependency_copies(tmp_path):
    from roboscenario.runtime import refresh_sources, source_signature

    core = tmp_path / "robogogogo"
    design = core / "src/robogogogo/design"
    design.mkdir(parents=True)
    (core / "pyproject.toml").write_text("[project]\n")
    css = design / "base.css"
    css.write_text(":root { --accent: blue; }")
    before = source_signature([core])
    css.write_text(":root { --accent: green; }")
    assert before != source_signature([core])
    assert "--refresh-package" in refresh_sources([core])
    assert "--reinstall-package" in refresh_sources([core])


def test_background_lifecycle_returns_reuses_and_stops(tmp_path):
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
