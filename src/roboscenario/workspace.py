"""One-at-a-time local generation with persistent status and preserved artifacts."""

import copy
import json
import os
import re
import signal
import subprocess
import sys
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
        if job.get("kind") == "household-robot":
            progress = folder / "data" / f"seed-{job['seed']}" / "progress.json"
            try:
                if (
                    progress.is_file()
                    and not progress.is_symlink()
                    and progress.stat().st_size < 128000
                ):
                    value = json.loads(progress.read_text())
                    if (
                        value.get("schema") == "roboscenario-household-robot-progress-v1"
                        and value.get("task_revision") == job["task_revision"]
                    ):
                        job["robot_progress"] = value
                        if job["status"] == "running":
                            message = {
                                "preparing": "Preparing the robot scene and checking its motion path.",
                                "running": "Running native Panda arm and gripper actions; recording contacts and camera frames.",
                                "saving": "Saving the robot recording and contact measurements.",
                            }.get(value.get("phase"))
                            if message:
                                job["message"] = message
            except (OSError, ValueError):
                pass
        if job.get("kind") == "household-cleanup":
            progress = folder / "data/progress.json"
            try:
                if (
                    progress.is_file()
                    and not progress.is_symlink()
                    and progress.stat().st_size < 128000
                ):
                    value = json.loads(progress.read_text())
                    if (
                        value.get("schema") == "roboscenario-household-cleanup-progress-v1"
                        and value.get("task_revision") == job["task_revision"]
                    ):
                        job["robot_progress"] = value
                        if job["status"] == "running":
                            message = {
                                "preparing": "Preparing the mobile robot and room.",
                                "running": "Cleaning up toys with native arm, gripper and base actions.",
                                "saving": "Saving the cleanup recording and measurements.",
                            }.get(value.get("phase"))
                            if message:
                                job["message"] = message
            except (OSError, ValueError):
                pass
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
        from .authoring import build_scenario
        from .catalog import recipe_cards

        scenario = build_scenario(value, preview=preview)
        recipe = scenario.recipe
        definition = next(item for item in recipe_cards() if item["id"] == recipe)
        train, validation = len(scenario.train_seeds), len(scenario.validation_seeds)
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
                "scenario": json.loads(json.dumps(scenario.to_dict())),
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

    def latest_kitchen(self, manifest_sha256):
        with self.lock:
            identities = [
                (job["created_at"], job["id"])
                for job in self.jobs.values()
                if job.get("kind") == "kitchen" and job["manifest_sha256"] == manifest_sha256
            ]
        return self.get(max(identities)[1]) if identities else None

    def submit_kitchen(self, seed):
        from .kitchen import digest
        from .kitchen_web import kitchen_manifest, kitchen_runner

        manifest = kitchen_manifest(self.checkout)
        runner = kitchen_runner(self.checkout)
        if manifest is None or runner is None:
            raise ValueError(
                "This checkout needs the local RoboCasa native runtime to test the kitchen."
            )
        if type(seed) is not int or seed not in manifest["seeds"]:
            raise ValueError("Choose one of the recipe's scene seeds.")
        with self.lock:
            if self.closed or any(job["status"] in ACTIVE for job in self.jobs.values()):
                raise ValueError(
                    "The workspace is busy. Finish or stop the active run before testing again."
                )
            identity = uuid.uuid4().hex
            folder = self.runs / identity
            folder.mkdir()
            write_json(folder / "config.json", manifest)
            job = {
                "id": identity,
                "status": "queued",
                "created_at": time.time(),
                "finished_at": None,
                "kind": "kitchen",
                "label": "Cedar & Sage",
                "seed": seed,
                "attempts": 1,
                "manifest_sha256": digest(manifest),
                "message": "Waiting to check the kitchen.",
            }
            self.jobs[identity] = job
            self._save(job)
            self.pool.submit(self._check_kitchen, identity, runner, seed)
            return copy.deepcopy(job)

    def _check_kitchen(self, identity, launcher, seed):
        folder = self.runs / identity
        try:
            self._update(
                identity,
                status="running",
                message="Building the room, settling objects and checking native contacts.",
            )
            exit_code = self._command(
                identity,
                [
                    "env",
                    f"ROBOSCENARIO_STOCK_MANIFEST={folder / 'config.json'}",
                    "bash",
                    str(launcher),
                    "render",
                    "--seed",
                    str(seed),
                    "--output",
                    str(folder / "data"),
                ],
                allowed_exit_codes=(0, 2),
            )
            receipt = self.get(identity).get("summary")
            if not receipt or receipt.get("physics_passed") is not True:
                raise RuntimeError(
                    "The simulator did not return a passing kitchen physics receipt."
                )
            rendered = receipt.get("rendering", {}).get("status")
            if exit_code == 0 and rendered == "complete":
                self._update(identity, status="complete", message="Scene check passed.")
            elif exit_code == 2 and rendered == "failed":
                self._update(
                    identity,
                    status="complete",
                    message="Physics passed, but camera rendering failed. Open the simulator log for details.",
                )
            else:
                raise RuntimeError("The simulator returned an incomplete kitchen render receipt.")
        except Cancelled:
            self._update(
                identity,
                status="cancelled",
                message="Scene check stopped. Available artifacts are preserved.",
            )
        except Exception as error:
            self._update(identity, status="error", message=str(error))
        finally:
            self._update(identity, finished_at=time.time())

    def submit_household_robot(self, room, value):
        from .domestic_model import ROOMS
        from .household_robot import task_config
        from .household_tasks import TRIALS
        from .kitchen_web import native_room_runner

        if (
            room not in TRIALS
            or not isinstance(value, dict)
            or set(value) != {"seed", "asset", "goal"}
        ):
            raise ValueError("Choose a listed robot trial and scene seed.")
        if type(value["seed"]) is not int or value["seed"] not in ROOMS[room]["seeds"]:
            raise ValueError("Choose a listed scene seed.")
        trial = next(
            (t for t in TRIALS[room] if (t["asset"], t["goal"]) == (value["asset"], value["goal"])),
            None,
        )
        if trial is None:
            raise ValueError("Choose a listed robot trial.")
        runner = native_room_runner(self.checkout, "run-household-robot.sh")
        if runner is None:
            raise ValueError("The native Panda runtime is unavailable.")
        config = task_config(room, trial["asset"], trial["goal"], cameras=("manipulation",))
        with self.lock:
            if self.closed or any(job["status"] in ACTIVE for job in self.jobs.values()):
                raise ValueError("The workspace is busy. Finish or stop the active run first.")
            identity = uuid.uuid4().hex
            folder = self.runs / identity
            folder.mkdir()
            write_json(folder / "config.json", config.to_dict())
            job = dict(
                id=identity,
                kind="household-robot",
                status="queued",
                created_at=time.time(),
                finished_at=None,
                room=room,
                **value,
                attempts=1,
                label=trial["label"],
                task_revision=config.kwargs["task_revision"],
                message="Waiting to start the robot trial.",
            )
            self.jobs[identity] = job
            self._save(job)
            self.pool.submit(self._run_household_robot, identity, runner)
            return copy.deepcopy(job)

    def _run_household_robot(self, identity, runner):
        folder, job = self.runs / identity, self.get(identity)
        try:
            self._update(
                identity,
                status="running",
                message="Preparing the robot scene and checking its motion path.",
            )
            code = self._command(
                identity,
                [
                    "bash",
                    str(runner),
                    "render",
                    "--task-config",
                    str(folder / "config.json"),
                    "--seeds",
                    str(job["seed"]),
                    "--output",
                    str(folder / "data"),
                ],
                allowed_exit_codes=(0, 1, 2),
            )
            summary = self.get(identity).get("summary", {})
            if (
                summary.get("schema") != "roboscenario-household-robot-campaign-v1"
                or summary.get("task_revision") != job["task_revision"]
                or any(summary.get(k) != job[k] for k in ("room", "asset", "goal"))
                or summary.get("trials") != 1
                or summary.get("policy") != "scripted"
                or [r.get("seed") for r in summary.get("runs", [])] != [job["seed"]]
                or summary.get("passed") is not (code == 0)
                or bool(summary.get("physics_errors", 0)) is not (code == 2)
            ):
                raise RuntimeError("The robot did not return a complete, matching trial receipt.")
            if code == 2:
                self._update(
                    identity,
                    status="error",
                    message="Native physics became unstable. The invalid trial and completed transitions are preserved for diagnosis.",
                )
                return
            self._update(
                identity,
                status="complete",
                message="Robot trial passed."
                if summary["passed"]
                else "Robot trial did not pass. The failed episode and contact measurements are preserved.",
            )
        except Cancelled:
            self._update(
                identity,
                status="cancelled",
                message="Robot trial stopped. Completed transitions and available recordings are preserved.",
            )
        except Exception as error:
            self._update(identity, status="error", message=str(error))
        finally:
            self._update(identity, finished_at=time.time())

    def submit_household_cleanup(self, room, value):
        from .domestic_model import ROOMS
        from .household_cleanup_trials import revision
        from .kitchen_web import native_room_runner

        if (
            room != "living-room"
            or not isinstance(value, dict)
            or set(value) != {"seed"}
            or type(value["seed"]) is not int
            or value["seed"] not in ROOMS[room]["seeds"]
        ):
            raise ValueError("Choose a listed living-room seed for mobile cleanup.")
        runner = native_room_runner(self.checkout, "run-household-cleanup.sh")
        if runner is None:
            raise ValueError("The native mobile robot runtime is unavailable.")
        with self.lock:
            if self.closed or any(job["status"] in ACTIVE for job in self.jobs.values()):
                raise ValueError("The workspace is busy. Finish or stop the active run first.")
            identity = uuid.uuid4().hex
            folder = self.runs / identity
            folder.mkdir()
            job = dict(
                id=identity,
                kind="household-cleanup",
                status="queued",
                room=room,
                created_at=time.time(),
                finished_at=None,
                seed=value["seed"],
                asset="all-toys",
                goal="cleanup",
                attempts=1,
                label="Mobile robot: clean up all six toys",
                task_revision=revision(),
                message="Waiting to start mobile toy cleanup.",
            )
            self.jobs[identity] = job
            self._save(job)
            self.pool.submit(self._run_household_cleanup, identity, runner)
            return copy.deepcopy(job)

    def _run_household_cleanup(self, identity, runner):
        from .household_cleanup_trials import SCHEMA

        folder, job = self.runs / identity, self.get(identity)
        try:
            self._update(identity, status="running", message="Preparing the mobile robot and room.")
            code = self._command(
                identity,
                [
                    "bash",
                    str(runner),
                    "render",
                    "--seed",
                    str(job["seed"]),
                    "--task-revision",
                    job["task_revision"],
                    "--output",
                    str(folder / "data"),
                ],
                allowed_exit_codes=(0, 1, 2),
            )
            summary = self.get(identity).get("summary", {})
            if (
                summary.get("schema") != SCHEMA
                or summary.get("task_revision") != job["task_revision"]
                or summary.get("seed") != job["seed"]
                or summary.get("room") != job["room"]
                or summary.get("policy") != "scripted"
                or summary.get("manual_assistance") is not False
                or summary.get("passed") is not (code == 0)
                or summary.get("native_resets_between_tasks") != 0
                or summary.get("source_changed") is not False
            ):
                raise RuntimeError("Cleanup did not return a complete, matching native receipt.")
            toys = ["toy-car", "toy-train", "building-block", "play-ball", "robot-toy", "teddy"]
            final = summary.get("final", {})
            if summary["passed"] and (
                summary.get("assets") != toys
                or [row.get("asset") for row in summary.get("results", [])] != toys
                or not all(row.get("passed") is True for row in summary["results"])
                or set(final) != set(toys)
                or not all(
                    row.get("inside") is True
                    and row.get("receiver_floor_supported") is True
                    and row.get("released") is True
                    and 0 <= row.get("speed_m_s", 1) < 0.05
                    for row in final.values()
                )
                or summary.get("global_settled_ticks", 0) < 20
            ):
                raise RuntimeError("Cleanup did not verify all six released, settled toys.")
            if not summary.get("physics_valid"):
                raise RuntimeError("Cleanup physics was invalid. The failed trial is preserved.")
            self._update(
                identity,
                status="complete",
                message="All six toys put away."
                if summary["passed"]
                else "Cleanup did not pass. The recording and measurements are preserved.",
            )
        except Cancelled:
            self._update(
                identity,
                status="cancelled",
                message="Cleanup stopped. Available recordings and transitions are preserved.",
            )
        except Exception as error:
            self._update(identity, status="error", message=str(error))
        finally:
            self._update(identity, finished_at=time.time())

    def _update(self, identity, **changes):
        with self.lock:
            self.jobs[identity].update(changes)
            self._save(self.jobs[identity])

    def _command(self, identity, command, *, allowed_exit_codes=(0,)):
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
            if process.returncode not in allowed_exit_codes:
                raise RuntimeError(
                    f"Command failed (exit {process.returncode}). Open the run log for details."
                )
            return process.returncode

    def _generate(self, identity):
        folder = self.runs / identity
        try:
            self._update(
                identity,
                status="preparing",
                message="Preparing the simulator. First setup may take several minutes; existing installs are reused.",
            )
            provider = Scenario.from_dict(self.jobs[identity]["scenario"]).runtime
            if provider not in ("robosuite", "maniskill", "application"):
                raise ValueError(
                    "Provider runtime must be installed explicitly; no installer is guessed"
                )
            runtime_options = {"provider": provider} if provider == "maniskill" else {}
            python = (
                sys.executable
                if provider == "application"
                else ensure_simulator(
                    self.root,
                    checkout=self.checkout,
                    run=lambda args: self._command(identity, args),
                    **runtime_options,
                )
            )
            from .runtime import prepare_provider_runtime

            prepare_provider_runtime(
                Scenario.from_dict(self.jobs[identity]["scenario"]),
                python,
                lambda args: self._command(identity, args),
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
        job = self.get(identity)
        folder = self.runs / identity
        if name == "run.log":
            path = folder / name
        elif job.get("kind") == "household-robot" and name in {
            "robot.gif",
            "final.png",
            "episode.rwepisode",
            "trial.json",
            "robot-frame.jpg",
        }:
            path = (
                folder
                / "data"
                / f"seed-{job['seed']}"
                / (
                    "summary.json"
                    if name == "trial.json"
                    else "current.jpg"
                    if name == "robot-frame.jpg"
                    else name
                )
            )
        elif job.get("kind") == "household-cleanup" and name in {
            "robot.gif",
            "trace.json",
            "camera-samples.json",
            "robot-frame.jpg",
            "trial.json",
        }:
            path = (
                folder
                / "data"
                / (
                    "summary.json"
                    if name == "trial.json"
                    else "current.jpg"
                    if name == "robot-frame.jpg"
                    else name
                )
            )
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
        if job["status"] != "complete" or job.get("kind") in (
            "preview",
            "kitchen",
            "household-robot",
            "household-cleanup",
        ):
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
