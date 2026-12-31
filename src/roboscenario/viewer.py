"""Serve saved RoboScenario pickups for read-only replay on loopback."""

import http.client
import json
import os
import re
import subprocess
import sys
import webbrowser
from functools import lru_cache
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from threading import Lock

API_REVISION = "roboscenario-workspace-v98"
_STATIC = {
    "/": ("index.html", "text/html"),
    "/sensors": ("sensors.html", "text/html"),
    "/sensors.js": ("sensors.js", "text/javascript"),
    "/sensors.css": ("sensors.css", "text/css"),
    "/workspace.css": ("workspace.css", "text/css"),
    "/workspace.js": ("workspace.js", "text/javascript"),
    "/stage.js": ("stage.js", "text/javascript"),
}


def managed_environment():
    """Identify the installed launch environment without importing a simulator."""
    try:
        signature = (Path(sys.prefix) / ".roboscenario-installed").read_text().strip()
    except (OSError, UnicodeError):
        return None
    return signature if re.fullmatch("[a-f0-9]{64}", signature) else None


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


def _kitchen_status(row):
    """Compare only the opened trial. Playback must also work with missing packages."""
    try:
        from . import recordings

        revision = recordings.pickup_runtime()["roboassets"]["commit"]
        result = recordings._comparison(row, revision)
    except (
        ImportError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
    ):
        return {"status": "unavailable"}
    return dict(
        status=result["status"],
        assets_revision=revision,
        recipe_fields=result.get("changed_recipe_fields", []),
        design_fields=result.get("changed_design_fields", []),
    )


def _link_repeats(rows):
    """A repeat keeps the request even when the resolved scene or design changes."""
    by_id = {row["id"]: row for row in rows if row.get("vla")}
    for row in by_id.values():
        origin = row.get("repeat_of")
        if not isinstance(origin, dict) or not isinstance(origin.get("trial"), str):
            continue
        source = by_id.get(origin["trial"])
        if not source or source is row:
            continue
        revision = ((source.get("runtime") or {}).get("roboassets") or {}).get("commit")
        if (
            not source.get("capture_sha256")
            or origin.get("capture_sha256") != source["capture_sha256"]
            or origin.get("assets_revision") != revision
            or any(source.get(k) != row.get(k) for k in ("task", "seed", "object", "robot"))
        ):
            continue
        row["original_trial"] = source["id"]
        source.setdefault("repeated_trials", []).append(row["id"])


def _link_revisions(rows):
    """Keep exact kitchen matches separate from a change in produce sampling."""
    groups, stock = {}, {}
    fields = ("task", "seed", "scene", "design", "object", "robot", "control", "hz", "channels")
    for row in rows:
        revision = ((row.get("runtime") or {}).get("roboassets") or {}).get("commit")
        if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
            continue
        if not row.get("vla") or any(row.get(k) is None for k in fields):
            continue
        key = json.dumps([row[k] for k in fields], sort_keys=True)
        groups.setdefault(key, {}).setdefault(revision, []).append(row)

        design = row["design"]
        recipe = design.get("recipe") if isinstance(design, dict) else None
        if not isinstance(recipe, dict) or recipe.get("template") != row["scene"]:
            continue
        # Only pair the original fixed stock with a named set. Never drop
        # explicit swaps, task ingredients or any other design choices.
        base = recipe.copy()
        sampled = "produce" in base
        if sampled:
            choices = base.pop("produce")
            if not isinstance(choices, dict) or not choices:
                continue
        setup = [row[k] for k in fields if k != "design"]
        key = json.dumps([*setup, dict(design, recipe=base)], sort_keys=True)
        stock.setdefault(key, {}).setdefault(sampled, []).append((revision, row))

    for versions in groups.values():
        if len(versions) < 2:
            continue
        for revision, matches in versions.items():
            peers = {k: v[0]["id"] for k, v in versions.items() if k != revision}
            for row in matches:
                row["other_revisions"] = peers

    for variants in stock.values():
        if len(variants) != 2:
            continue
        for sampled, matches in variants.items():
            # Prefer the same release when it spans the sampler change.
            # History is newest first, including retries of the same seed.
            others = variants[not sampled]
            preferred = {}
            for commit, peer in others:
                preferred.setdefault(commit, peer)
            for revision, row in matches:
                commit = revision if revision in preferred else others[0][0]
                row["produce_variant"] = dict(
                    id=preferred[commit]["id"], assets=commit, sampled=not sampled
                )


def make_server(port, workspace, server_instance=None, checkout=None):
    from .kitchen.activity_language import describe
    from .sensor_review import SensorReview

    workspace = Path(workspace).resolve()
    collection = workspace / "pickups"
    sensors = SensorReview(workspace, checkout, collection=collection)

    listing_lock = Lock()
    complete = {}

    def listing(read):
        # Concurrent visits to recordings and routines share one disk scan.
        with listing_lock:
            revision = None
            if not sensors.episodes.is_symlink() and sensors.episodes.is_dir():
                stat = sensors.episodes.stat()
                revision = (stat.st_ino, stat.st_mtime_ns)
            else:
                complete.clear()
            return read(revision)

    @lru_cache(maxsize=1)
    def saved_trials(revision):
        from .workspace_runs import history

        return history(collection, cache=complete)

    @lru_cache(maxsize=1)
    def trial_list(revision):
        from .tasks import TASKS

        tasks = {t.action: t for t in TASKS}
        # Derived display labels and links must disappear with their peers.
        rows = [dict(r) for r in saved_trials(revision)] if revision else []
        for row in rows:
            if task := tasks.get(row.get("task")):
                row["task_label"] = task.label
                if task.collection:
                    row["collection"] = task.collection
                if caption := describe(row):
                    row["episode_instruction"] = caption["instruction"]
        _link_revisions(rows)
        _link_repeats(rows)
        body = _encode(rows)
        return body, f'"{sha256(body).hexdigest()}"'

    def plan_previews():
        from .tasks import PLANNED, TASKS

        folder = workspace / "task-previews"
        if folder.is_symlink():
            return {}
        result = {}
        for task in (*TASKS, *PLANNED):
            path = folder / f"{task.action}.mp4"
            if not path.is_symlink() and path.is_file():
                result[f"/api/task-plans/{path.name}"] = path
        return result

    class Handler(BaseHTTPRequestHandler):
        def _local_request(self):
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0].lower() not in allowed:
                return False
            self.path = self.path.partition("?")[0]
            return True

        def _gallery_headers(self, etag):
            from . import runtime

            self.send_header("ETag", etag)
            # New tasks may select a new kitchen revision before anyone records
            # another trial. Refresh this header even when the list is unchanged.
            try:
                revision = runtime.expected_revisions()["roboassets"]
            except (OSError, KeyError, ValueError, subprocess.SubprocessError):
                return  # Keep saved playback available without a working checkout.
            if re.fullmatch("[0-9a-f]{40}", revision):
                self.send_header("X-RoboAssets-Revision", revision)

        def _send(self, body, mime="application/json", status=200, download=None, etag=None):
            self.send_response(status)
            self.send_header(
                "Content-Type",
                mime
                if mime in ("image/png", "image/jpeg", "image/webp", "video/mp4", "application/zip")
                else mime + "; charset=utf-8",
            )
            if etag:
                self._gallery_headers(etag)
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Cache-Control",
                "private, max-age=600" if mime in ("image/jpeg", "image/webp") else "no-store",
            )
            frame = "SAMEORIGIN" if self.path == "/sensors" else "DENY"
            self.send_header("X-Frame-Options", frame)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, message):
            self._send(_encode({"error": message}), status=status)

        def do_GET(self):
            if not self._local_request():
                return self.send_error(404)
            if self.path == "/api/task-plans":
                from .task_catalog import catalog

                plans = catalog()
                previews = plan_previews()
                for plan in plans["planned"]:
                    url = f"/api/task-plans/{plan['action']}.mp4"
                    if url in previews:
                        plan["preview"] = url
                return self._send(_encode(plans))
            if self.path.startswith("/api/task-plans/"):
                try:
                    return self._send(plan_previews()[self.path].read_bytes(), "video/mp4")
                except (KeyError, OSError):
                    return self._error(404, "No preview available")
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
                        return self._send(
                            result, "image/jpeg" if self.path.endswith(".jpg") else "image/png"
                        )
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
                routines_path = re.fullmatch(
                    r"/api/routines(?:/(gallery)|/([0-9a-f]{40})(?:/([0-9a-f]{32}))?)?", self.path
                )
                if routines_path:
                    from . import routines, runtime

                    # Read only this revision's existing episodes. No checkout,
                    # installation or substitution from the current kitchen.
                    rows = listing(saved_trials)
                    gallery, requested, trial = routines_path.groups()
                    latest = runtime.expected_revisions()["roboassets"]
                    if gallery:
                        return self._send(_encode(routines.gallery(rows, latest)))
                    if not requested:
                        return self._send(_encode(routines.available(rows, latest)))
                    groups = routines.gallery(rows, latest, assets=requested, trial=trial)
                    return self._send(
                        _encode({k: v for g in groups for k, v in g["routines"].items()})
                    )
                if self.path == "/api/trials" or self.path.startswith("/api/trials/"):
                    from . import workspace_runs

                    if self.path == "/api/trials":
                        body, etag = listing(trial_list)
                        if self.headers.get("If-None-Match") == etag:
                            self.send_response(304)
                            self._gallery_headers(etag)
                            self.end_headers()
                            return
                        return self._send(body, etag=etag)
                    clip = re.fullmatch(r"/api/trials/([0-9a-f]{32})/preview\.webp", self.path)
                    if clip:
                        return self._send(workspace_runs.preview(collection, clip[1]), "image/webp")
                    clip = re.fullmatch(r"/api/trials/([0-9a-f]{32})/([a-z]+)\.mp4", self.path)
                    if clip:
                        uid, view = clip.groups()
                        return self._send(
                            workspace_runs.video(collection, uid, view),
                            "video/mp4",
                            download=f"{view}-{uid}.mp4",
                        )
                    thumbnail = re.fullmatch(r"/api/trials/([0-9a-f]{32})/kitchen\.jpg", self.path)
                    if thumbnail:
                        return self._send(
                            workspace_runs.thumbnail(collection, thumbnail[1]), "image/jpeg"
                        )
                    match = re.fullmatch(
                        r"/api/trials/([0-9a-f]{32})(?:/(capture|vla)\.zip|/player)?", self.path
                    )
                    if not match:
                        return self._error(404, "Unknown trial")
                    uid, kind = match.groups()
                    if kind:
                        payload = workspace_runs.export(collection, uid, kind)
                        return self._send(payload, "application/zip", download=f"{kind}-{uid}.zip")
                    if self.path.endswith("/player"):
                        data = workspace_runs.read(collection, uid, sensors, player=True)
                    else:
                        data = workspace_runs.read(collection, uid, sensors)
                    if (data.get("design") or {}).get("recipe"):
                        data["kitchen_status"] = _kitchen_status(data)
                    if caption := describe(data):
                        data["activity_caption"] = caption
                    return self._send(_encode(data))
            except (BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, OSError, TypeError, KeyError, IndexError):
                return self._error(404, "Scene or recording unavailable")
            self.send_error(404)

        def do_POST(self):
            self.send_error(405, "The pickup viewer is read-only")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    allowed = {f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}"}
    identity = _encode(
        {
            "product": "roboscenario",
            "api_revision": API_REVISION,
            "environment": managed_environment(),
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
