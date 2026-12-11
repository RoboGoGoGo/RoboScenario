"""Local interactive robot sessions, separate from recorded robot trials."""

import math

from .current_rooms import current_room
from .domestic_model import ROOMS
from .household_live_actions import GRASP_TOYS
from .kitchen_live import LiveKitchenBusy, NativeRoomSession
from .kitchen_web import native_room_runner


class LiveHouseholdRobot(NativeRoomSession):
    room_label = "living-room robot"
    log_name = "living-room-robot-view.log"

    def start(self, value):
        if (
            not isinstance(value, dict)
            or "seed" not in value
            or set(value) - {"seed", "assets", "layout"}
            or type(value["seed"]) is not int
            or value["seed"] not in ROOMS["living-room"]["seeds"]
        ):
            raise ValueError("Choose a listed living-room seed.")
        assets = value.get("assets", "authored")
        if assets not in ("authored", "scanned"):
            raise ValueError("Choose authored or scanned toy assets.")
        layout, assets = current_room("living-room", value.get("layout"), assets)
        from .storage_scene import LAYOUT, validate_live_layout

        validate_live_layout("living-room", layout)
        if assets == "scanned":
            from .scanned_room_detail import scanned_toy_profile_available

            if not scanned_toy_profile_available():
                raise ValueError("The qualified local scanned-toy profile is unavailable.")
        runner = native_room_runner(self.jobs.checkout, "open-household-robot.sh")
        if runner is None:
            raise ValueError("The native household robot runtime is unavailable.")
        if assets == "scanned":
            from .source_pillow_detail import source_pillow_rover_profile_available

            extra = ("--assets", assets) + (("--layout", layout) if layout else ())
            if source_pillow_rover_profile_available():
                extra += ("--source-pillows",)
            return self._launch(runner, value["seed"], {"action": "frame"}, extra_args=extra)
        if layout:
            extra = ("--layout", layout)
            if layout == LAYOUT:
                from .source_pillow_detail import source_pillow_rover_profile_available

                if source_pillow_rover_profile_available():
                    extra += ("--source-pillows",)
            return self._launch(runner, value["seed"], {"action": "frame"}, extra_args=extra)
        return self._launch(runner, value["seed"], {"action": "frame"})

    def update(self, session, value):
        valid = isinstance(value, dict) and (
            value in ({"action": "frame"}, {"action": "reset"}, {"action": "cancel-grasp"})
            or (set(value) == {"grasp"} and value["grasp"] in GRASP_TOYS)
            or (set(value) == {"primary_camera"} and value["primary_camera"] in ("front", "scene"))
            or (
                set(value) == {"camera"}
                and value["camera"] in ("left", "right", "up", "down", "near", "far")
            )
            or (
                set(value) == {"view"}
                and value["view"] in ("play", "overview", "storage", "lounge", "media", "reading")
            )
            or (
                set(value) == {"focus"}
                and isinstance(value["focus"], str)
                and len(value["focus"]) <= 64
            )
        )
        if isinstance(value, dict) and set(value) == {"drive", "arm", "gripper"}:
            valid = (
                type(value["gripper"]) in (int, float)
                and value["gripper"] in (-1, 1)
                and all(
                    isinstance(value[key], list)
                    and len(value[key]) == count
                    and all(
                        type(n) in (int, float) and math.isfinite(n) and -1 <= n <= 1
                        for n in value[key]
                    )
                    for key, count in (("drive", 3), ("arm", 6))
                )
            )
        if not valid:
            raise ValueError("Choose valid live robot controls.")
        return self._update(session, value)


def install_robot_view_routes(app, jobs, manual, robot):
    from fastapi import HTTPException

    base = "/api/living-room/robot-view"

    @app.post(base, status_code=201)
    def start_robot_view(value: dict):
        try:
            with manual.mode_lock:
                if manual.session:
                    raise LiveKitchenBusy("End manual live view before entering robot view.")
                if any(
                    j["status"] in ("queued", "preparing", "running", "stopping")
                    for j in jobs.list()
                ):
                    raise LiveKitchenBusy(
                        "Finish or stop the active run before entering robot view."
                    )
                return robot.start(value)
        except LiveKitchenBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post(base + "/{session}")
    def update_robot_view(session: str, value: dict):
        try:
            return robot.update(session, value)
        except KeyError as exc:
            raise HTTPException(404, "Robot view ended. Enter robot view again.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post(base + "/{session}/stop", status_code=204)
    def stop_robot_view(session: str):
        robot.stop(session)
