"""Batch discovery and camera replays for the local workspace."""

import json
import re
import time
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from threading import Lock
from zipfile import BadZipFile

import numpy as np

from .. import HOME
from ..room_rgbd_capture import local_file
from .batch import name, validate_plan

_ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, OverflowError, RecursionError)


# Bound image allocation for up to 145 seconds of 10 Hz playback.
MAX_PAIRS = 1450


class Monitor:
    def __init__(self, root):
        self.root = root
        spec = local_file(root, "plan.json")
        self.started = spec.stat().st_mtime
        doc = json.loads(spec.read_bytes())
        validate_plan(doc)
        # In historical mixed plans Home training attempts precede the other splits.
        self.jobs = [job for job in doc["attempts"] if job["room"] == HOME]
        self.ingredients = doc.get("ingredients")
        self.board = doc.get("board", False)
        self.bare = doc.get("bare", False)
        self.refrigerated = doc.get("refrigerated", False)
        self.stocked = doc.get("stocked", False)
        self.shelf = doc.get("shelf", "groceries") if self.stocked else None
        self.mobile = doc.get("mobile", False)
        self.shuttle = doc.get("shuttle", False)
        self.storage = doc.get("storage")
        self.stacked = doc.get("stacked", False)
        self.first_seed = doc["first_seed"]
        self.rooms = list(dict.fromkeys(job["room"] for job in self.jobs))
        self.ids = {name(job): i for i, job in enumerate(self.jobs)}
        self.done = {}
        self.lock = Lock()
        self.index_time = None

    def read(self, i):
        job = self.jobs[i]
        source = local_file(self.root, name(job) + "/source/manifest.json")
        row = json.loads(source.read_bytes())
        if any(row[key] != job[key] for key in ("seed", "task", "room", "item", "controller")):
            raise ValueError("Attempt disagrees with plan")
        if row.get("ingredients") != job.get("ingredients"):
            raise ValueError("Attempt uses different ingredients")
        outcome = row["outcome"]
        control = job["controller"] != "teacher"
        passed = outcome["passed"]
        recorded = not control and passed
        published = (
            local_file(self.root, name(job) + "/sensors/manifest.json") if recorded else source
        )
        return dict(
            i=i,
            text=row["instruction"],
            robot=row["robot"],
            **({"refrigerator": row["refrigerator"]} if row.get("refrigerator") else {}),
            passed=passed,
            reason=outcome["failure"],
            events=outcome["events"],
            pairs=row["steps"] // 25 if recorded else 0,
            when=published.stat().st_mtime,
        )

    def _pending(self, path):
        """Use file milestones only. Never load provisional sensor or trajectory data."""
        key, _, suffix = path.name.removeprefix(".trial-").rpartition("-")
        i = self.ids.get(key)
        if i is None or i in self.done or not suffix or path.is_symlink() or not path.is_dir():
            return None
        when = path.stat().st_mtime
        phase = "simulation"
        for part, state in (
            ("source", "simulation"),
            ("sensors", "cameras"),
            ("sensors/observations", "cameras"),
            ("sensors/observations/000", "cameras"),
            ("sensors/manifest.json", "verification"),
        ):
            marker = path / part
            if marker.is_symlink():
                return None
            if marker.exists():
                when = max(when, marker.stat().st_mtime)
                phase = state
        return dict(i=i, phase=phase, when=when)

    def snapshot(self):
        with self.lock:
            pending = {}
            for path in self.root.iterdir():
                if path.name.startswith(".trial-"):
                    try:
                        row = self._pending(path)
                    except OSError:  # Published or moved between directory reads.
                        continue
                    if row and (row["i"] not in pending or row["when"] > pending[row["i"]]["when"]):
                        pending[row["i"]] = row
                    continue
                i = self.ids.get(path.name)
                if i is not None and i not in self.done:
                    try:
                        self.done[i] = self.read(i)
                    except _ERRORS:
                        self.done[i] = dict(i=i, error="Invalid attempt", when=time.time())
            index = self.root / "index.json"
            finished = index.is_file() and not index.is_symlink()
            if finished and index.stat().st_mtime_ns != self.index_time:
                report = json.loads(index.read_bytes())
                for i, attempt in enumerate(report["attempts"][: len(self.jobs)]):
                    if "error" in attempt:
                        self.done[i] = dict(i=i, error=attempt["error"], when=index.stat().st_mtime)
                    elif i not in self.done or "error" in self.done[i]:
                        self.done[i] = self.read(i)
                self.index_time = index.stat().st_mtime_ns
            for i, row in self.done.items():
                if row.get("pairs"):
                    row["hd"] = (self.root / name(self.jobs[i]) / "hd/manifest.json").is_file()
            stage = "collected" if finished else "collecting"
            if not finished and (self.root / ".collection-paused").is_file():
                stage = "paused"
            return dict(
                stage=stage,
                name=self.root.name,
                started=self.started,
                now=time.time(),
                pending=[v for i, v in pending.items() if i not in self.done and not finished],
                rows=sorted(self.done.values(), key=lambda r: -r["when"]),
            )

    def recording(self, i):
        if type(i) is not int or not 0 <= i < len(self.jobs) or not self.read(i)["pairs"]:
            raise ValueError("Choose a successful recorded attempt")
        folder = self.root / name(self.jobs[i])
        if folder.is_symlink() or (folder / "sensors").is_symlink():
            raise ValueError("Invalid recording directory")
        return folder

    @lru_cache(maxsize=12)
    def sheet(self, i):
        from PIL import Image

        with self.lock:
            count = self.done.get(i, {}).get("pairs", 0)
        if not 0 < count <= MAX_PAIRS:
            raise ValueError("No recorded preview")
        base = name(self.jobs[i]) + "/sensors/observations/000"
        canvas = Image.new("RGB", (448 * 8, 160 * (count // 8 + 1)))
        for j in range(count + 1):
            with np.load(
                local_file(self.root, f"{base}/{j * 25:06}.npz"), allow_pickle=False
            ) as frame:
                for k, key in enumerate(("front_rgb", "wrist_rgb")):
                    canvas.paste(
                        Image.fromarray(frame[key]), (448 * (j % 8) + 224 * k, 160 * (j // 8))
                    )
        buffer = BytesIO()
        canvas.save(buffer, format="JPEG", quality=92, subsampling=0)
        return buffer.getvalue()


@lru_cache(maxsize=512)
def _load(folder, stamp):
    """Skip older experiments without parsing large historical plan files."""
    with (folder / "plan.json").open("rb") as stream:
        if b'roboscenario.kitchen-plan/2"' not in stream.read(256):
            return None
    return Monitor(folder)


class Batches:
    """Only enumerate direct children of the workspace's recording root."""

    def __init__(self, root):
        self.root = root
        self.index = {}
        self.lock = Lock()

    def catalog(self):
        with self.lock:
            index = {}
            if self.root.is_dir() and not self.root.is_symlink():
                for folder in self.root.iterdir():
                    if folder.name.startswith(".") or folder.is_symlink():
                        continue
                    spec = folder / "plan.json"
                    try:
                        if not spec.is_file() or spec.is_symlink():
                            continue
                        stat = spec.stat()
                        stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
                        monitor = _load(folder, stamp)
                    except _ERRORS:
                        continue
                    if monitor and monitor.jobs:
                        key = sha256(f"{folder.name}:{stamp}".encode()).hexdigest()
                        index[key] = monitor
            self.index = index
            return sorted(
                [
                    dict(
                        id=k,
                        name=m.root.name,
                        started=m.started,
                        rooms=m.rooms,
                        ingredients=m.ingredients,
                        board=m.board,
                        bare=m.bare,
                        mobile=m.mobile,
                        shuttle=m.shuttle,
                        stacked=m.stacked,
                        storage=m.storage,
                        refrigerated=m.refrigerated,
                        stocked=m.stocked,
                        shelf=m.shelf,
                        first_seed=m.first_seed,
                        paused=(m.root / ".collection-paused").is_file(),
                    )
                    for k, m in index.items()
                ],
                key=lambda item: item["started"],
                reverse=True,
            )

    def _monitor(self, key):
        with self.lock:
            monitor = self.index.get(key)
        if not monitor or self.root.is_symlink() or monitor.root.is_symlink():
            raise ValueError("Unknown batch")
        return monitor

    def render(self, batch, attempt):
        from .review import render

        folder = self._monitor(batch).recording(attempt)
        return {"frames": render(folder)}

    def request(self, path):
        if path == "/api/batches":
            return self.catalog()
        match = re.fullmatch(
            r"/api/batches/([a-f0-9]{64})/(jobs|status|preview/([0-9]{1,8})\.jpg"
            r"|hd/([0-9]{1,8})/([a-z]+)/([0-9]{1,4})\.jpg)",
            path,
        )
        if not match:
            raise ValueError("Unknown batch request")
        key, kind, attempt, hd, view, frame = match.groups()
        monitor = self._monitor(key)
        if hd is not None:
            from .review import image

            return image(monitor.recording(int(hd)), int(frame), view)
        if kind == "jobs":
            return monitor.jobs
        if kind == "status":
            return monitor.snapshot()
        try:
            return monitor.sheet(int(attempt))
        except BadZipFile as exc:
            raise ValueError("Invalid camera frame") from exc
