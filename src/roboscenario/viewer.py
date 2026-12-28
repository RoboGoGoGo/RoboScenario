"""Serve the RoboScenario task workspace on loopback."""

import http.client
import json
import os
import re
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from threading import Lock

from . import tasks

API_REVISION = "roboscenario-workspace-v50"
_STATIC = {
    "/": ("index.html", "text/html"),
    "/sensors": ("sensors.html", "text/html"),
    "/sensors.js": ("sensors.js", "text/javascript"),
    "/sensors.css": ("sensors.css", "text/css"),
    "/workspace.css": ("workspace.css", "text/css"),
    "/workspace.js": ("workspace.js", "text/javascript"),
    "/stage.js": ("stage.js", "text/javascript"),
}


def app_url(port):
    return f"http://127.0.0.1:{port}/"


def running_app(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/api/app")
        response = connection.getresponse()
        value = json.loads(response.read(100000)) if response.status == 200 else None
        if isinstance(value, dict) and value.get("product") == "roboscenario":
            return value
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return None


def _encode(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


def make_server(port, workspace, server_instance=None, checkout=None):
    from .sensor_review import SensorReview

    workspace = Path(workspace).resolve()
    collection = workspace / "pickups"
    sensors = SensorReview(workspace, checkout, collection=collection)
    simulation = Lock()

    @lru_cache(maxsize=8)
    def preview(seed):
        return _encode(tasks.round_setup(seed))

    @lru_cache(maxsize=1)
    def trial_list(revision):
        # Episodes are immutable and published by atomic rename. New and
        # removed trials both change the parent directory timestamp.
        from .workspace_runs import history

        return _encode(history(collection))

    class Handler(BaseHTTPRequestHandler):
        def _local_request(self, *, post=False):
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0].lower() not in allowed:
                return False
            if post and self.headers.get_all("Origin", []) != ["http://" + hosts[0].lower()]:
                return False
            self.path = self.path.partition("?")[0]
            return True

        def _send(self, body, mime="application/json", status=200, download=None):
            self.send_response(status)
            self.send_header(
                "Content-Type",
                mime
                if mime in ("image/png", "image/jpeg", "application/zip")
                else mime + "; charset=utf-8",
            )
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Cache-Control", "private, max-age=600" if mime == "image/jpeg" else "no-store"
            )
            frame = "SAMEORIGIN" if self.path == "/sensors" else "DENY"
            self.send_header("X-Frame-Options", frame)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, message):
            self._send(_encode({"error": message}), status=status)

        def _missing_assets(self):
            self._error(
                503,
                "Room tools are missing. Use make run from the RoboScenario checkout "
                "or install the assets extra in your Python environment.",
            )

        def do_GET(self):
            if not self._local_request():
                return self.send_error(404)
            if self.path == "/api/app":
                return self._send(identity)
            if self.path in _STATIC:
                name, mime = _STATIC[self.path]
                body = files("roboscenario.workspace_data").joinpath(name).read_bytes()
                return self._send(body, mime)
            if self.path == "/favicon.ico":
                self.send_response(204)
                return self.end_headers()
            if self.path == "/api/sensors" or self.path.startswith("/api/sensors/"):
                try:
                    result = sensors.request(self.path)
                    if isinstance(result, bytes):
                        return self._send(result, "image/png")
                    body = _encode(result)
                    return self._send(body)
                except (BrokenPipeError, ConnectionResetError):
                    # The browser may abandon a prefetched frame on a mode switch.
                    return
                except (OSError, TypeError, ValueError):
                    return self._error(
                        404, "Sensor frame unavailable. Refresh the list or verify the recording."
                    )
            try:
                if self.path == "/api/tasks":
                    from .task_catalog import catalog

                    return self._send(_encode(catalog()))
                match = re.fullmatch(r"/api/tasks/shuffle/([0-9]{1,10})", self.path)
                if match:
                    return self._send(preview(int(match[1])))
                if self.path == "/api/trials" or self.path.startswith("/api/trials/"):
                    from . import workspace_runs

                    if self.path == "/api/trials":
                        if sensors.episodes.is_symlink() or not sensors.episodes.is_dir():
                            return self._send(b"[]")
                        stat = sensors.episodes.stat()
                        return self._send(trial_list((stat.st_ino, stat.st_mtime_ns)))
                    match = re.fullmatch(
                        r"/api/trials/([0-9a-f]{32})(?:/(capture|vla)\.zip)?", self.path
                    )
                    if not match:
                        return self._error(404, "Unknown trial")
                    uid, kind = match.groups()
                    if kind:
                        payload = workspace_runs.export(collection, uid, kind)
                        return self._send(payload, "application/zip", download=f"{kind}-{uid}.zip")
                    return self._send(_encode(workspace_runs.read(collection, uid, sensors)))
            except ModuleNotFoundError as exc:
                if exc.name == "roboassets":
                    return self._missing_assets()
                return self._error(503, "Start with the asset-camera extra for sensor recording.")
            except (BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, OSError, TypeError, KeyError, IndexError):
                return self._error(404, "Scene or recording unavailable")
            self.send_error(404)

        def do_POST(self):
            if (
                not self._local_request(post=True)
                or self.path not in ("/api/tasks/run", "/api/tasks/record", "/api/trials/render")
                or self.headers.get_content_type() != "application/json"
            ):
                return self.send_error(403)
            try:
                lengths = self.headers.get_all("Content-Length", [])
                if len(lengths) != 1 or "Transfer-Encoding" in self.headers:
                    raise ValueError
                size = int(lengths[0])
                if not 0 < size <= 4096:
                    raise ValueError
                request = json.loads(self.rfile.read(size))
                if not isinstance(request, dict):
                    raise ValueError
                fields = {
                    "/api/tasks/run": {"seed"},
                    "/api/tasks/record": {"seed", "demo"},
                    "/api/trials/render": {"id"},
                }
                if set(request) != fields[self.path]:
                    raise ValueError
            except (TypeError, ValueError, RecursionError):
                return self._error(400, "Invalid request")
            if not simulation.acquire(blocking=False):
                return self._error(409, "Another trial is running. Try again when it finishes.")
            try:
                from . import workspace_runs

                if self.path == "/api/tasks/run":
                    recipe = tasks.shuffle(request["seed"])
                    result = tasks.run("lift", recipe["object"], seed=recipe["seed"], preview=True)
                elif self.path == "/api/trials/render":
                    result = workspace_runs.studio(collection, request["id"], sensors)
                else:
                    uid = tasks.record(collection, **request)
                    result = workspace_runs.read(collection, uid, sensors)
                body = _encode(result)
            except ModuleNotFoundError as exc:
                if exc.name == "roboassets":
                    return self._missing_assets()
                return self._error(503, "Start with the asset-camera extra for sensor recording.")
            except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
                return self._error(400, "Could not run this scene with the selected controls.")
            except (OSError, ImportError):
                return self._error(
                    503,
                    "Recording storage or graphics runtime unavailable. Check the local workspace.",
                )
            except (ArithmeticError, RuntimeError):
                return self._error(500, "The simulation stopped before scoring the trial.")
            finally:
                simulation.release()
            self._send(body)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    allowed = {f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}"}
    identity = _encode(
        {
            "product": "roboscenario",
            "api_revision": API_REVISION,
            "workspace": str(workspace),
            "server_pid": os.getpid(),
            "server_instance": server_instance,
        }
    )
    return server


def serve(*, port, workspace, no_browser=False, server_instance=None, checkout=None):
    with make_server(port, workspace, server_instance, checkout) as server:
        url = app_url(server.server_port)
        print(f"RoboScenario workspace\n{url}", flush=True)
        if not no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
