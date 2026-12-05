"""One-at-a-time local generation with persistent status and preserved artifacts."""

import copy
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .generate import write_json
from .runtime import ensure_simulator
from .scenario import Scenario

ACTIVE = {"queued", "preparing", "running", "stopping"}


class Cancelled(Exception):
    pass


class Workspace:
    def __init__(self, root, *, checkout=None):
        self.root = Path(root).resolve()
        self.checkout = Path(checkout).resolve() if checkout else None
        self.runs = self.root / "jobs"
        self.runs.mkdir(parents=True, exist_ok=True)
        import fcntl

        self.lease = (self.root / ".server.lock").open("a")
        try:
            fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lease.close()
            raise ValueError(
                "Another RoboScenario is using this workspace; open its URL."
            ) from None
        self.lock = threading.RLock()
        self.export_lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="roboscenario")
        self.jobs, self.processes, self.cancelled = {}, {}, set()
        self.closed = False
        for path in self.runs.glob("*/job.json"):
            try:
                value = json.loads(path.read_text())
                if value["id"] != path.parent.name or not re.fullmatch(
                    r"[0-9a-f]{32}", value["id"]
                ):
                    continue
                if value["status"] in ACTIVE:
                    value.update(
                        status="interrupted",
                        message="The app stopped before this run finished. Start a new run; recordings are preserved.",
                    )
                    write_json(path, value)
                self.jobs[value["id"]] = value
            except (ValueError, KeyError, OSError):
                continue

    def _save(self, job):
        write_json(self.runs / job["id"] / "job.json", job)

    def list(self):
        with self.lock:
            return [
                copy.deepcopy(job)
                for job in sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)
            ]

    def get(self, identity):
        with self.lock:
            if identity not in self.jobs:
                raise KeyError("Run not found")
            job = copy.deepcopy(self.jobs[identity])
        folder = self.runs / identity
        summary = folder / "data/summary.json"
        if summary.is_file():
            try:
                job["summary"] = json.loads(summary.read_text())
            except (ValueError, OSError):
                pass  # The next poll will retry a transient partial read.
        job["dataset_ready"] = (folder / "data/dataset.zip").is_file()
        job["report_ready"] = (folder / "data/report.html").is_file()
        log = folder / "run.log"
        if log.is_file():
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 16000))
                job["log"] = stream.read().decode(errors="replace")
        else:
            job["log"] = ""
        return job

    def scene(self, identity):
        with self.lock:
            if identity not in self.jobs:
                raise KeyError("Run not found")
        path = self.runs / identity / "scene.json"
        if not path.is_file():
            return None
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            raise ValueError("Invalid live scene")
        value = json.loads(path.read_text())
        if value.get("schema") != "robogogogo-live-scene-v1":
            raise ValueError("Unsupported live scene")
        return value

    def submit(self, value, *, preview=False):
        from .catalog import RECIPES
        from .world import World, default_world

        common = {"camera_size", "recipe", "world", "seed", "target", "program"}
        allowed = common if preview else common | {"train_count", "validation_count"}
        if set(value) - allowed:
            raise ValueError("Unsupported generation options")
        train, validation = value.get("train_count", 2), value.get("validation_count", 1)
        if any(type(n) is not int or not 1 <= n <= 128 for n in (train, validation)):
            raise ValueError("Choose 1–128 training and validation episodes (256 total maximum)")
        recipe = value.get("recipe", "workcell-pick-place-v1")
        definition = next((item for item in RECIPES if item["id"] == recipe), None)
        if definition is None:
            raise ValueError("Choose a supported scenario")
        seed = value.get("seed", 0)
        if type(seed) is not int or not 0 <= seed < 90000:
            raise ValueError("Layout seed must be an integer in [0, 90000)")
        world = (
            World.from_dict(value.get("world", default_world())).to_dict()
            if definition["world_editor"]
            else None
        )
        scenario = Scenario(
            train_seeds=tuple(range(seed, seed + train)),
            validation_seeds=tuple(range(100000 + seed, 100000 + seed + validation)),
            camera_size=value.get("camera_size", 256),
            recipe=recipe,
            world=world,
            max_steps=definition["max_steps"],
            target=value.get("target", "block"),
            program=value.get("program"),
        )
        with self.lock:
            if self.closed:
                raise ValueError("The workspace is shutting down")
            if any(job["status"] in ACTIVE for job in self.jobs.values()):
                raise ValueError(
                    "A generation job is already active. Wait for it or stop it first."
                )
            identity = uuid.uuid4().hex
            folder = self.runs / identity
            folder.mkdir()
            write_json(folder / "config.json", scenario.to_dict())
            job = {
                "id": identity,
                "status": "queued",
                "created_at": time.time(),
                "message": "Waiting to start",
                "scenario": scenario.to_dict(),
                "origin": "user",
                "attempts": 0 if preview else train + validation,
                "kind": "preview" if preview else "generation",
                "label": scenario.instruction[:120]
                if recipe == "workcell-program-v1"
                else definition["name"],
                "finished_at": None,
            }
            self.jobs[identity] = job
            self._save(job)
            self.pool.submit(self._generate, identity)
            return copy.deepcopy(job)

    def _update(self, identity, **changes):
        with self.lock:
            self.jobs[identity].update(changes)
            self._save(self.jobs[identity])

    def _command(self, identity, command):
        folder = self.runs / identity
        env = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "MS_ASSET_DIR": os.environ.get("MS_ASSET_DIR", str(self.root / "assets/maniskill")),
            "MUJOCO_GL": os.environ.get("MUJOCO_GL", "egl"),
            "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(self.root / "cache/uv")),
            "UV_PYTHON_INSTALL_DIR": str(self.root / "cache/python"),
            "ROBOSCENARIO_ASSET_CACHE": os.environ.get(
                "ROBOSCENARIO_ASSET_CACHE", str(self.root / "assets")
            ),
        }
        # The managed runtime owns its dependency copies and editable scenario source.
        with (folder / "run.log").open("a") as log:
            with self.lock:
                if identity in self.cancelled:
                    raise Cancelled()
                process = subprocess.Popen(
                    command,
                    cwd=folder,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
                self.processes[identity] = process
            interrupted = None
            while process.poll() is None:
                with self.lock:
                    cancelled = identity in self.cancelled
                if cancelled:
                    if interrupted is None:
                        try:
                            os.killpg(process.pid, signal.SIGINT)
                        except ProcessLookupError:
                            pass
                        interrupted = time.monotonic()
                    elif time.monotonic() - interrupted > 10:
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                time.sleep(0.2)
            with self.lock:
                self.processes.pop(identity, None)
                if identity in self.cancelled:
                    raise Cancelled()
            if process.returncode:
                raise RuntimeError(
                    f"Command failed (exit {process.returncode}). Open the run log for details."
                )

    def _generate(self, identity):
        folder = self.runs / identity
        try:
            self._update(
                identity,
                status="preparing",
                message="Preparing the simulator. First setup may take several minutes; existing installs are reused.",
            )
            provider = (
                "maniskill"
                if self.jobs[identity]["scenario"]["recipe"].startswith("maniskill-")
                else "robosuite"
            )
            runtime_options = {"provider": provider} if provider == "maniskill" else {}
            python = ensure_simulator(
                self.root,
                checkout=self.checkout,
                run=lambda args: self._command(identity, args),
                **runtime_options,
            )
            self._update(
                identity,
                status="running",
                message="Loading the native scene and cameras…"
                if self.jobs[identity].get("kind") == "preview"
                else "Generating episodes. Watch the native cameras below.",
            )
            if self.jobs[identity].get("kind") == "preview":
                self._command(
                    identity,
                    [
                        python,
                        "-m",
                        "roboscenario.preview",
                        "--config",
                        str(folder / "config.json"),
                        "--output",
                        str(folder / "scene.json"),
                    ],
                )
                message = "Environment preview ready. Generate episodes to watch the robot move."
            else:
                self._command(
                    identity,
                    [
                        python,
                        "-m",
                        "roboscenario",
                        "generate",
                        "--config",
                        str(folder / "config.json"),
                        "--output",
                        str(folder / "data"),
                        "--report",
                        "--live-output",
                        str(folder / "scene.json"),
                        "--realtime",
                    ],
                )
                message = "Generation finished. The last camera frame and recordings are available."
            self._update(identity, status="complete", message=message)
        except Cancelled:
            self._update(
                identity,
                status="cancelled",
                message="Stopped. Completed and partial recordings are preserved.",
            )
        except Exception as error:
            self._update(identity, status="error", message=str(error))
        finally:
            self._update(identity, finished_at=time.time())

    def cancel(self, identity):
        with self.lock:
            if identity not in self.jobs:
                raise KeyError("Run not found")
            if self.jobs[identity]["status"] in ACTIVE:
                self.cancelled.add(identity)
                self._update(
                    identity, status="stopping", message="Stopping and saving available recordings…"
                )
        return self.get(identity)

    def file(self, identity, name):
        self.get(identity)
        folder = self.runs / identity
        if name == "run.log":
            path = folder / name
        elif name in {
            "report.html",
            "summary.json",
            "scenario.json",
            "dataset.json",
            "dataset.zip",
        }:
            path = folder / "data" / name
        elif re.fullmatch(r"(?:train|validation)-[0-9]{6}\.zip", name):
            path = folder / "data" / name
        else:
            raise KeyError("Artifact not found")
        if not path.is_file() or path.is_symlink():
            raise KeyError("Artifact not found")
        return path

    def export_dataset(self, identity):
        from robogogogo.workbench.datasets import export_dataset_bundle, inspect_dataset

        from .generate import export_policy_dataset

        job = self.get(identity)
        if job["status"] != "complete" or job.get("kind") == "preview":
            raise ValueError("Finish a generation run before exporting its dataset")
        folder = self.runs / identity / "data"
        with self.export_lock:
            if not (folder / "dataset.json").exists():
                export_policy_dataset(folder)
            inspect_dataset(folder)
            target = folder / "dataset.zip"
            if not target.exists():
                temporary = folder / (".dataset-" + uuid.uuid4().hex + ".zip")
                try:
                    export_dataset_bundle(folder, temporary)
                    temporary.replace(target)
                finally:
                    temporary.unlink(missing_ok=True)
        return {"download": f"/api/runs/{identity}/files/dataset.zip"}

    def close(self):
        with self.lock:
            self.closed = True
            for job in self.jobs.values():
                if job["status"] in ACTIVE:
                    self.cancelled.add(job["id"])
        self.pool.shutdown(wait=True)
        self.lease.close()
