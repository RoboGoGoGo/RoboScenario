"""Private material-room rover session adapter; current room routes opt in later."""

import math

from .domestic_model import ROOMS
from .kitchen_live import LiveKitchenBusy, NativeRoomSession
from .kitchen_web import native_room_runner


class LiveMaterialRover(NativeRoomSession):
    room_label = "bedroom robot"
    log_name = "bedroom-robot-view.log"

    def __init__(self, jobs, *, qualified=True):
        super().__init__(jobs)
        self.qualified = qualified

    def start(self, value):
        from .bedroom_current_materials import resolve_room

        if (
            not isinstance(value, dict)
            or set(value) - {"seed", "layout", "assets"}
            or type(value.get("seed")) is not int
            or value["seed"] not in ROOMS["bedroom"]["seeds"]
            or value.get("assets", "authored") != "authored"
            or value.get("layout", "rover-cad-dresser") != "rover-cad-dresser"
        ):
            raise ValueError("Choose a listed current bedroom and seed")
        scene = resolve_room()
        if self.qualified:
            from .material_rover_release import verify

            try:
                verify(scene.lock()["scene_sha256"])
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise ValueError("The qualified current bedroom rover is unavailable") from error
        runner = native_room_runner(self.jobs.checkout, "open-bedroom-robot.sh")
        if runner is None:
            raise ValueError("The isolated material rover runtime is unavailable")
        return self._launch(
            runner,
            value["seed"],
            {"action": "frame"},
            extra_args=("--current",) if self.qualified else (),
        )

    def update(self, session, value):
        valid = isinstance(value, dict) and (
            value in ({"action": "frame"}, {"action": "reset"})
            or set(value) == {"primary_camera"}
            and value["primary_camera"] in ("front", "scene")
            or set(value) == {"view"}
            and isinstance(value["view"], str)
            and value["view"] in ROOMS["bedroom"]["views"]
            or set(value) == {"camera"}
            and value["camera"] in ("left", "right", "up", "down", "near", "far")
        )
        if isinstance(value, dict) and set(value) == {"drive", "arm", "gripper"}:
            valid = (
                type(value["gripper"]) in (int, float)
                and value["gripper"] in (-1, 1)
                and all(
                    isinstance(value[key], list)
                    and len(value[key]) == count
                    and all(
                        type(x) in (int, float) and math.isfinite(x) and abs(x) <= 1
                        for x in value[key]
                    )
                    for key, count in (("drive", 3), ("arm", 6))
                )
            )
        if not valid:
            raise ValueError("Choose valid native rover controls")
        return self._update(session, value)


def install_material_rover_routes(app, jobs, manual, robot):
    from fastapi import HTTPException

    base = "/api/bedroom/robot-view"

    @app.post(base, status_code=201)
    def start_rover(value: dict):
        try:
            with manual.mode_lock:
                if manual.session:
                    raise LiveKitchenBusy("End manual live view before entering robot view")
                if any(
                    j["status"] in ("queued", "preparing", "running", "stopping")
                    for j in jobs.list()
                ):
                    raise LiveKitchenBusy("Finish the active run before entering robot view")
                return robot.start(value)
        except LiveKitchenBusy as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, str(error)) from error

    @app.post(base + "/{session}")
    def update_rover(session: str, value: dict):
        try:
            return robot.update(session, value)
        except KeyError as error:
            raise HTTPException(404, "Robot view ended. Enter robot view again.") from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    @app.post(base + "/{session}/stop", status_code=204)
    def stop_rover(session: str):
        robot.stop(session)
