"""Upgrade only the managed process attached to this checkout and port."""

import json
import socket
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from roboscenario import server_control as control
from roboscenario import viewer


def test_viewer_identifies_the_installed_launcher_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    assert viewer.managed_environment() is None
    marker = tmp_path / ".roboscenario-installed"
    marker.write_text("incomplete")
    assert viewer.managed_environment() is None
    marker.write_text("c" * 64)
    assert viewer.managed_environment() == "c" * 64


@pytest.mark.parametrize("change", ["backend", "environment"])
def test_run_replaces_a_previous_managed_revision(tmp_path, change):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    instance = uuid4().hex
    patch = (
        "viewer.API_REVISION = 'previous'"
        if change == "backend"
        else "viewer.managed_environment = lambda: 'a' * 64"
    )
    command = [
        sys.executable,
        "-c",
        "import sys; from roboscenario import viewer; "
        f"{patch}; "
        "viewer.serve(port=int(sys.argv[1]), workspace=sys.argv[2], "
        "no_browser=True, server_instance=sys.argv[3])",
        str(port),
        str(tmp_path),
        instance,
    ]
    old = subprocess.Popen(command, start_new_session=True)
    record = tmp_path / f"server-{port}.json"
    record.write_text(json.dumps({"pid": old.pid, "instance": instance}))
    options = dict(port=port, workspace=tmp_path)
    try:
        for _ in range(150):
            if control.running_app(port) is not None:
                break
            time.sleep(0.1)
        old_app = control.running_app(port)
        if change == "backend":
            assert old_app["api_revision"] == "previous"
        else:
            assert old_app["api_revision"] == control.API_REVISION
            assert old_app["environment"] == "a" * 64
        assert control.start_background(**options, no_browser=True) == 0
        old.wait(timeout=5)
        live = control.running_app(port)
        assert live["api_revision"] == control.API_REVISION
        assert live["environment"] == control.managed_environment()
        assert live["server_pid"] != old.pid
        assert json.loads(record.read_text())["instance"] == live["server_instance"]
        assert control.start_background(**options, no_browser=True) == 0
        assert control.running_app(port) == live
    finally:
        if old.poll() is None:
            old.terminate()
            old.wait(timeout=5)
        if control.running_app(port) is not None:
            control.stop_background(**options)


@pytest.mark.parametrize("case", ["foreign", "foreground", "no_receipt", "wrong_pid", "changed"])
def test_update_leaves_other_servers_alone(tmp_path, monkeypatch, case):
    port = 8766
    live = {
        "workspace": str(tmp_path / "other" if case == "foreign" else tmp_path),
        "server_instance": None if case == "foreground" else "managed",
        "server_pid": 999,
        "api_revision": "previous",
    }
    if case != "no_receipt":
        (tmp_path / f"server-{port}.json").write_text(
            json.dumps({"pid": 998 if case == "wrong_pid" else 999, "instance": "managed"})
        )
    answers = iter(
        [live, {**live, "api_revision": control.API_REVISION} if case == "changed" else live]
    )
    monkeypatch.setattr(control, "running_app", lambda port: next(answers))
    monkeypatch.setattr(control.os, "kill", lambda *args: pytest.fail("signaled another process"))
    with pytest.raises(ValueError):
        control.start_background(port=port, workspace=tmp_path, no_browser=True)
