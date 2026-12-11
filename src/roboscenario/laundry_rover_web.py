"""Exclusive, request-stepped native rover sessions in the current laundry."""

import math

from .kitchen_live import LiveKitchenBusy, NativeRoomSession
from .kitchen_web import native_room_runner
from .laundry_model import SEEDS, VIEWS


class LiveLaundryRover(NativeRoomSession):
    room_label = "laundry robot"
    log_name = "laundry-robot-view.log"

    def __init__(self, jobs, *, qualified=True):
        super().__init__(jobs)
        self.qualified = qualified

    def start(self, value):
        from .laundry_latched_scene import resolve_latched_room

        if (
            not isinstance(value, dict) or set(value) - {"seed", "layout"}
            or type(value.get("seed")) is not int or value["seed"] not in SEEDS
            or value.get("layout", "rover") != "rover"
        ):
            raise ValueError("Choose the current laundry and a listed seed")
        scene = resolve_latched_room()
        if self.qualified:
            from .laundry_rover_release import verify

            try:
                verify(scene.lock()["scene_sha256"])
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise ValueError("The qualified current laundry rover is unavailable") from error
        runner = native_room_runner(self.jobs.checkout, "open-laundry-robot.sh")
        if runner is None:
            raise ValueError("The isolated laundry rover runtime is unavailable")
        return self._launch(
            runner, value["seed"], {"action": "frame"},
            extra_args=() if self.qualified else ("--candidate",),
        )

    def update(self, session, value):
        valid = isinstance(value, dict) and (
            value in ({"action": "frame"}, {"action": "reset"})
            or set(value) == {"primary_camera"} and value["primary_camera"] in ("front", "scene")
            or set(value) == {"view"} and isinstance(value["view"], str) and value["view"] in VIEWS
            or set(value) == {"camera"} and value["camera"] in ("left", "right", "up", "down", "near", "far")
        )
        if isinstance(value, dict) and set(value) == {"drive", "arm", "gripper"}:
            valid = (
                type(value["gripper"]) in (int, float) and value["gripper"] in (-1, 1)
                and all(
                    isinstance(value[key], list) and len(value[key]) == count
                    and all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1 for v in value[key])
                    for key, count in (("drive", 3), ("arm", 6))
                )
            )
        if not valid:
            raise ValueError("Choose valid native laundry rover controls")
        return self._update(session, value)


def install_laundry_rover_routes(app, jobs, manual, robot):
    from fastapi import HTTPException

    base = "/api/laundry/robot-view"

    @app.post(base, status_code=201)
    def start(value: dict):
        try:
            with manual.mode_lock:
                if manual.session:
                    raise LiveKitchenBusy("End manual live view before entering robot view")
                if any(j["status"] in ("queued", "preparing", "running", "stopping") for j in jobs.list()):
                    raise LiveKitchenBusy("Finish the active run before entering robot view")
                return robot.start(value)
        except LiveKitchenBusy as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, str(error)) from error

    @app.post(base + "/{session}")
    def update(session: str, value: dict):
        try:
            return robot.update(session, value)
        except KeyError as error:
            raise HTTPException(404, "Robot view ended. Enter robot view again.") from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    @app.post(base + "/{session}/stop", status_code=204)
    def stop(session: str):
        robot.stop(session)
