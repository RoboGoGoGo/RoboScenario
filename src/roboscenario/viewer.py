"""Serve the RoboScenario task workspace on loopback."""

import http.client
import json
import os
import re
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import Lock

from . import HOME

API_REVISION = "roboscenario-workspace-v49"
_STATIC = {
    "/": ("index.html", "text/html"),
    "/sensors": ("sensors.html", "text/html"),
    "/sensors.js": ("sensors.js", "text/javascript"),
    "/sensors.css": ("sensors.css", "text/css"),
    "/workspace.css": ("workspace.css", "text/css"),
    "/workspace.js": ("workspace.js", "text/javascript"),
    "/monitor.html": ("monitor.html", "text/html"),
    "/monitor.js": ("monitor.js", "text/javascript"),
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

    sensors = SensorReview(workspace, checkout)
    simulation = Lock()

    @lru_cache(maxsize=1)
    def batches():
        from .kitchen.monitor import Batches

        return Batches(sensors.root)

    @lru_cache(maxsize=1)
    def scene_list():
        from .scene_trials import manipulation_catalog

        return _encode(manipulation_catalog())

    @lru_cache(maxsize=8)
    def scene_detail(
        name,
        diagnostics=False,
        single=False,
        seed=None,
        ingredients=None,
        board=False,
        bare=False,
        mobile=False,
        two_way=False,
        stacked=False,
        transfer=None,
        refrigerated=False,
        shelf="groceries",
    ):
        if name != HOME:
            raise ValueError("Unknown workspace scene")
        from .scene_trials import describe, manipulation

        return _encode(
            describe(name)
            if diagnostics
            else manipulation(
                name,
                single=single,
                seed=seed,
                ingredients=ingredients,
                board=board,
                bare=bare,
                mobile=mobile,
                two_way=two_way,
                stacked=stacked,
                transfer=transfer,
                refrigerated=refrigerated,
                shelf=shelf,
            )
        )

    @lru_cache(maxsize=1)
    def trial_list(revision):
        # Episodes are immutable and published by atomic rename. New and
        # removed trials both change the parent directory timestamp.
        from .workspace_runs import history

        return _encode([trial for trial in history(workspace) if trial["scene"] == HOME])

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
                if self.path == "/api/batches" or self.path.startswith("/api/batches/"):
                    result = batches().request(self.path)
                    if isinstance(result, bytes):
                        return self._send(result, "image/jpeg")
                    return self._send(_encode(result))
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
                        payload = workspace_runs.export(workspace, uid, kind)
                        return self._send(payload, "application/zip", download=f"{kind}-{uid}.zip")
                    return self._send(_encode(workspace_runs.read(workspace, uid, sensors)))
                if self.path == "/api/scenes":
                    return self._send(scene_list())
                if self.path.startswith("/api/scenes/"):
                    path = self.path.removeprefix("/api/scenes/")
                    setup, _, seed = path.partition("/start/")
                    setup, sep, foods = setup.partition("/items/")
                    setup, storage_path, transfer = setup.partition("/storage/")
                    setup, fridge_path, shelf = setup.partition("/fridge/")
                    return self._send(
                        scene_detail(
                            setup.removesuffix("/single")
                            .removesuffix("/board")
                            .removesuffix("/counter")
                            .removesuffix("/island")
                            .removesuffix("/shuttle")
                            .removesuffix("/stacked")
                            .removesuffix("/fridge"),
                            refrigerated=bool(fridge_path) or setup.endswith("/fridge"),
                            shelf=shelf if fridge_path else "groceries",
                            mobile=setup.endswith("/island"),
                            two_way=setup.endswith("/shuttle"),
                            transfer=transfer if storage_path else None,
                            stacked=setup.endswith("/stacked"),
                            bare=setup.endswith("/counter"),
                            board=setup.endswith("/board"),
                            single=setup.endswith("/single"),
                            ingredients=tuple(foods.split(",")) if sep else None,
                            seed=int(seed) if seed else None,
                        )
                    )
                if self.path.startswith("/api/diagnostics/"):
                    return self._send(
                        scene_detail(self.path.removeprefix("/api/diagnostics/"), True)
                    )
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
                or self.path
                not in (
                    "/api/tasks/run",
                    "/api/trials",
                    "/api/trials/render",
                    "/api/batches/render",
                )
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
                if self.path == "/api/tasks/run":
                    if set(request) != {"action", "object", "seed"}:
                        raise ValueError
                elif self.path == "/api/batches/render":
                    if set(request) != {"batch", "attempt"}:
                        raise ValueError
                elif self.path == "/api/trials/render":
                    if set(request) != {"id"}:
                        raise ValueError
                elif (
                    set(request)
                    not in (
                        {"scene", "task", "control"},
                        {"scene", "task", "control", "record"},
                    )
                    or request["scene"] != HOME
                ):
                    raise ValueError
            except (TypeError, ValueError, RecursionError):
                return self._error(400, "Invalid request")
            if not simulation.acquire(blocking=False):
                return self._error(409, "Another trial is running. Try again when it finishes.")
            try:
                from .workspace import run_trial

                if self.path == "/api/tasks/run":
                    from .tasks import run

                    result = run(
                        request["action"], request["object"], seed=request["seed"], preview=True
                    )
                elif self.path == "/api/batches/render":
                    result = batches().render(**request)
                elif self.path == "/api/trials/render" or "record" in request:
                    from . import workspace_runs

                    if self.path == "/api/trials/render":
                        result = workspace_runs.studio(workspace, request["id"], sensors)
                    else:
                        uid = workspace_runs.run(workspace, **request)
                        result = workspace_runs.read(workspace, uid, sensors)
                else:
                    result = run_trial(**request)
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
