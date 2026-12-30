"""Manage the local background app without detaching simulator jobs separately."""

import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time
from uuid import uuid4

from .viewer import API_REVISION, app_url, managed_environment, running_app


def _matches(app, workspace):
    return app is not None and app.get("workspace") == str(workspace)


def _outdated(app):
    return (
        app.get("api_revision") != API_REVISION or app.get("environment") != managed_environment()
    )


def _show_app(app, url, workspace, log, *, started, no_browser):
    if _outdated(app):
        raise ValueError(
            "RoboScenario is running a different backend. Stop that server and run this command again."
        )
    label = (
        "RoboScenario started in the background" if started else "RoboScenario is already running"
    )
    print(f"{label}.\n{url}\nWorkspace: {workspace}", flush=True)
    if app.get("server_instance") and log.is_file():
        print(f"Server log: {log}", flush=True)
    if not no_browser:
        import webbrowser

        webbrowser.open(url)
    return 0


def _stop_child(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _state_file(workspace, port):
    return workspace / f"server-{port}.json"


def start_background(*, port, workspace, checkout=None, no_browser=False, timeout=30):
    """Return when the matching loopback app is ready, with no terminal attached."""
    url = app_url(port)
    log = workspace / f"server-{port}.log"
    workspace.mkdir(parents=True, exist_ok=True)
    # Concurrent launch commands for the same workspace share the startup result.
    with (workspace / ".server-launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        app = running_app(port)
        started = False
        if _matches(app, workspace) and app.get("server_instance") and _outdated(app):
            # An asset upgrade can change the recipe sampler without changing the UI.
            # Only replace that particular managed process, never a foreground viewer.
            previous = app
            stop_background(port=port, workspace=workspace, expected=previous)
            deadline = time.monotonic() + min(5, timeout)
            while app == previous:
                if time.monotonic() >= deadline:
                    raise ValueError(f"Previous RoboScenario server still listening on {port}.")
                time.sleep(0.1)
                app = running_app(port)
        if not _matches(app, workspace):
            if app is not None:
                raise ValueError(f"Port {port} is in use by another RoboScenario workspace.")
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError as exc:
                    raise ValueError(f"Cannot start RoboScenario on port {port}: {exc}") from exc
            instance = uuid4().hex
            command = [
                sys.executable,
                "-m",
                "roboscenario",
                "--port",
                str(port),
                "--workspace",
                str(workspace),
                "--no-browser",
                "--server-instance",
                instance,
            ]
            if checkout is not None:
                command.extend(["--checkout", str(checkout)])
            with log.open("a") as stream:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            try:
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    app = running_app(port)
                    if _matches(app, workspace):
                        if (
                            app.get("server_instance") == instance
                            and app.get("server_pid") == process.pid
                        ):
                            record = _state_file(workspace, port)
                            tmp = record.with_suffix(f".{instance}.tmp")
                            try:
                                tmp.write_text(
                                    json.dumps({"pid": process.pid, "instance": instance})
                                )
                                tmp.replace(record)
                            finally:
                                tmp.unlink(missing_ok=True)
                            started = True
                        else:
                            _stop_child(process)
                        break
                    if process.poll() is not None:
                        raise ValueError(f"RoboScenario did not start. See {log}.")
                    time.sleep(0.1)
                else:
                    raise ValueError(
                        f"RoboScenario did not become ready within {timeout}s. See {log}."
                    )
            except BaseException:
                _stop_child(process)
                raise
    return _show_app(app, url, workspace, log, started=started, no_browser=no_browser)


def stop_background(*, port, workspace, expected=None):
    """Signal only a server authenticated by its local startup record and live identity."""
    record = _state_file(workspace, port)
    try:
        state = json.loads(record.read_text())
        pid, instance = state["pid"], state["instance"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("No managed background server for this workspace and port.") from None
    app = running_app(port)
    if (
        not _matches(app, workspace)
        or (expected is not None and app != expected)
        or type(pid) is not int
        or pid <= 1
        or not instance
        or app.get("server_instance") != instance
        or app.get("server_pid") != pid
    ):
        raise ValueError("No matching managed server is listening. No process was stopped.")
    os.kill(pid, signal.SIGTERM)
    print(f"Stopping RoboScenario on port {port}. Runs and logs stay in {workspace}.", flush=True)
    return 0
