"""Read-only local monitor for a RoboScenario kitchen batch and its camera replays."""

import argparse
import json
import re
import subprocess
import sys
import time
from functools import lru_cache
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image

from roboscenario.kitchen.batch import name, plan


class Monitor:
    def __init__(self, root, stage=None):
        self.root = root
        self.stage = stage
        spec = root / "plan.json"
        self.started = spec.stat().st_mtime
        doc = json.loads(spec.read_bytes())
        if doc != plan(doc["first_seed"], doc["train"], doc["validation"], doc["test"]):
            raise ValueError("Expected a frozen kitchen batch plan")
        self.jobs = doc["attempts"]
        self.ids = {name(job): i for i, job in enumerate(self.jobs)}
        self.done = {}
        self.lock = Lock()
        self.index_time = None

    def read(self, i):
        job = self.jobs[i]
        path = self.root / name(job)
        source = path / "source/manifest.json"
        row = json.loads(source.read_bytes())
        if any(row[key] != job[key] for key in ("seed", "task", "room", "item", "controller")):
            raise ValueError("Attempt disagrees with plan")
        outcome = row["outcome"]
        control = job["controller"] != "teacher"
        passed = outcome["passed"]
        recorded = not control and passed
        if recorded and not (path / "sensors/manifest.json").is_file():
            raise ValueError("Missing sensor manifest")
        return dict(
            i=i,
            text=row["instruction"],
            robot=row["robot"],
            passed=passed,
            reason=outcome["failure"],
            events=outcome["events"],
            pairs=row["steps"] // 25 if recorded else 0,
            when=path.stat().st_ctime,
        )

    def snapshot(self):
        with self.lock:
            for path in self.root.iterdir():
                i = self.ids.get(path.name)
                if i is not None and i not in self.done:
                    try:
                        self.done[i] = self.read(i)
                    except (ValueError, KeyError, OSError) as exc:
                        self.done[i] = dict(i=i, error=str(exc), when=time.time())
            index = self.root / "index.json"
            finished = index.is_file()
            if finished and index.stat().st_mtime_ns != self.index_time:
                report = json.loads(index.read_bytes())
                for i, attempt in enumerate(report["attempts"]):
                    if "error" in attempt:
                        self.done[i] = dict(i=i, error=attempt["error"], when=index.stat().st_mtime)
                    elif i not in self.done or "error" in self.done[i]:
                        self.done[i] = self.read(i)
                self.index_time = index.stat().st_mtime_ns
            stage = "collected" if finished else "collecting"
            if self.stage and self.stage.exists():
                stage = self.stage.read_text().strip()
            return dict(
                stage=stage,
                name=self.root.name,
                started=self.started,
                now=time.time(),
                rows=sorted(self.done.values(), key=lambda r: -r["when"]),
            )

    @lru_cache(maxsize=12)
    def sheet(self, i):
        with self.lock:
            count = self.done.get(i, {}).get("pairs", 0)
        if not 0 < count <= 300:
            raise ValueError("No recorded preview")
        base = self.root / name(self.jobs[i]) / "sensors/observations/000"
        canvas = Image.new("RGB", (448 * 6, 160 * (count // 6 + 1)))
        for j in range(count + 1):
            with np.load(base / f"{j * 25:06}.npz", allow_pickle=False) as frame:
                for k, key in enumerate(("front_rgb", "wrist_rgb")):
                    canvas.paste(
                        Image.fromarray(frame[key]), (448 * (j % 6) + 224 * k, 160 * (j // 6))
                    )
        buffer = BytesIO()
        canvas.save(buffer, format="JPEG", quality=92, subsampling=0)
        return buffer.getvalue()


def handler(monitor):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                if self.path == "/":
                    return self.send(
                        "text/html; charset=utf-8", Path(__file__).with_suffix(".html").read_bytes()
                    )
                if self.path == "/jobs":
                    return self.send("application/json", json.dumps(monitor.jobs).encode())
                if self.path == "/status":
                    return self.send("application/json", json.dumps(monitor.snapshot()).encode())
                match = re.fullmatch(r"/preview/([0-9]{1,8})\.jpg", self.path)
                if match:
                    return self.send("image/jpeg", monitor.sheet(int(match[1])))
            except (BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, KeyError, OSError) as exc:
                self.log_error("%s", exc)
                return self.send_error(503)
            self.send_error(404)

        def log_request(self, code, size=None):
            if code >= 400:
                super().log_request(code, size)

        def send(self, mime, data):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Cache-Control", "private, max-age=600" if mime == "image/jpeg" else "no-store"
            )
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

    return Handler


def running(root, port):
    """Recognize the same run by its name and the time its plan was frozen."""
    connection = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        connection.request("GET", "/status")
        response = connection.getresponse()
        status = json.loads(response.read(8 << 20))
        if (
            response.status == 200
            and isinstance(status, dict)
            and status.get("name") == root.name
            and status.get("started") == (root / "plan.json").stat().st_mtime
        ):
            return status
    except ConnectionRefusedError:
        return None
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        connection.close()
    raise ValueError(f"Port {port} is occupied or unavailable. Choose another MONITOR_PORT.")


def background(root, port, stage):
    if not (root / "plan.json").is_file():
        raise ValueError(f"No collection plan under {root}. Use BATCH=path/to/your/batch.")
    status = running(root, port)
    if status is None:
        log = root.parent / f"{root.name}-monitor-{port}.log"
        cmd = [sys.executable, __file__, str(root), "--port", str(port)]
        if stage:
            cmd.extend(["--stage", str(stage)])
        with log.open("a") as stream:
            child = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        for _ in range(100):
            time.sleep(0.1)
            status = running(root, port)
            if status or child.poll() is not None:
                break
        if not status:
            if child.poll() is None:
                child.terminate()
            raise ValueError(f"Dashboard did not become ready. See {log}.")
    print(
        f"http://127.0.0.1:{port}/  {root.name}  {status['stage']}  {len(status['rows'])} completed attempts"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--stage", type=Path, help="Optional collection and export stage file")
    parser.add_argument(
        "--background", action="store_true", help="Start or reuse the batch monitor"
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.background:
        try:
            background(args.root, args.port, args.stage)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        sys.exit(0)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(Monitor(args.root, args.stage)))
    print(f"http://127.0.0.1:{server.server_port}/", flush=True)
    server.serve_forever()
