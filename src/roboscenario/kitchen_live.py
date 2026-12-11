"""A single on-demand native simulator for the local fixture controls."""

import json
import select
import subprocess
import threading
from uuid import uuid4

from .kitchen_parts import PARTS
from .kitchen_web import kitchen_manifest, kitchen_runner


class LiveKitchenBusy(ValueError):
    pass


def validate_selection(value):
    if set(value) == {"part"}:
        part = value["part"]
        if isinstance(part, str) and part in PARTS:
            return
    elif set(value) in ({"object"}, {"object", "view"}):
        if all(isinstance(text, str) and 0 < len(text) <= 64 for text in value.values()):
            return
    raise ValueError("Choose a listed kitchen fixture or loose item.")


def validate_action(value):
    if "object" in value or "part" in value:
        return validate_selection(value)
    if set(value) == {"fraction"}:
        control = value["fraction"]
        if type(control) in (int, float) and 0 <= control <= 1:
            return
        raise ValueError("Choose a fixture position from 0 to 1.")
    if set(value) == {"action"} and value["action"] in ("pick", "place", "drop"):
        return
    if set(value) == {"point"} or set(value) == {"nudge"}:
        key, coordinates = next(iter(value.items()))
        low = 0 if key == "point" else -1
        if (
            isinstance(coordinates, list)
            and len(coordinates) == 2
            and all(type(x) in (int, float) and low <= x <= 1 for x in coordinates)
        ):
            return
    raise ValueError("Choose a valid fixture or item action.")


class NativeRoomSession:
    room_label = "kitchen"
    log_name = "kitchen-interaction.log"

    def __init__(self, jobs):
        self.jobs = jobs
        self.lock = threading.Lock()
        self.process = self.session = self.timer = None
        self.closed = False

    def _stop(self):
        if self.timer:
            self.timer.cancel()
        self.timer = self.session = None
        child, self.process = self.process, None
        if child is not None:
            try:
                child.stdin.close()
            except BrokenPipeError:
                pass
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()

    def _call(self, command, *, timeout=40):
        try:
            child = self.process
            child.stdin.write(json.dumps(command, allow_nan=False).encode() + b"\n")
            child.stdin.flush()
            if not select.select([child.stdout], [], [], timeout)[0]:
                raise TimeoutError
            frame = json.loads(child.stdout.readline(2_000_000))
            if not isinstance(frame, dict):
                raise ValueError("Expected a native kitchen frame.")
        except (OSError, ValueError) as error:
            self._stop()
            raise RuntimeError(
                f"The live {self.room_label} did not respond. See {self.log_name} in the workspace."
            ) from error
        if "unavailable" in frame:
            self._stop()
            raise RuntimeError(frame["unavailable"])
        if "error" in frame:
            raise ValueError(frame["error"])
        if self.timer:
            self.timer.cancel()

        def expire():
            with self.lock:
                if self.timer is timer:
                    self._stop()

        timer = threading.Timer(75, expire)
        self.timer = timer
        timer.daemon = True
        timer.start()
        return {**frame, "session": self.session}

    def _launch(self, runner, seed, selection, *, extra_args=()):
        with self.lock:
            if self.closed or self.process is not None:
                raise LiveKitchenBusy(
                    f"The live {self.room_label} is already open. Close it or wait for it to idle."
                )
            with (self.jobs.root / self.log_name).open("ab") as log:
                self.process = subprocess.Popen(
                    ["bash", str(runner), "interact", "--seed", str(seed), *extra_args],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=log,
                )
            self.session = uuid4().hex
            try:
                return self._call(selection, timeout=120)
            except (RuntimeError, ValueError):
                self._stop()
                raise

    def _update(self, session, value):
        with self.lock:
            if not self.session or self.session != session:
                raise KeyError(session)
            return self._call(value)

    def stop(self, session):
        with self.lock:
            if self.session and self.session == session:
                self._stop()

    def close(self):
        with self.lock:
            self.closed = True
            self._stop()


class LiveKitchen(NativeRoomSession):
    def start(self, seed, selection):
        validate_selection(selection)
        manifest = kitchen_manifest(self.jobs.checkout)
        runner = kitchen_runner(self.jobs.checkout)
        if runner is None or manifest is None:
            raise ValueError("This checkout needs the native RoboCasa runtime.")
        if type(seed) is not int or seed not in manifest["seeds"]:
            raise ValueError("Choose one of the kitchen's scene seeds.")
        return self._launch(runner, seed, selection)

    def update(self, session, value):
        validate_action(value)
        return self._update(session, value)
