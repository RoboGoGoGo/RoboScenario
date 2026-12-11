"""Interactive native material sessions. This API creates no recorded jobs."""

import math
import os
from importlib.resources import files
from pathlib import Path

from .kitchen_live import LiveKitchenBusy, NativeRoomSession


class LiveMaterials(NativeRoomSession):
    room_label = "material physics"
    log_name = "material-physics-interaction.log"

    def _call(self, command, *, timeout=40):
        # First-time native solver compilation is considerably slower than a frame.
        if command.get("action") == "detail" or "steps" in command:
            timeout = max(timeout, 120)
        return super()._call(command, timeout=max(timeout, 360) if "mode" in command else timeout)

    def start(self, value):
        if (
            not isinstance(value, dict)
            or set(value) != {"mode"}
            or value["mode"]
            not in (
                "cloth",
                "cloth-grip",
                "panda-cloth",
                "laundry-cloth",
                "liquid",
                "fiber",
                "soft-toy",
                "soft-toy-local",
                "sewn-garment",
            )
        ):
            raise ValueError("Choose an available material physics profile.")
        if value["mode"] == "sewn-garment":
            from .garment_profile import available

            if not available():
                raise ValueError("Prepare and qualify the current sewn-garment profile first.")
        if value["mode"] == "soft-toy":
            from .scanned_room_detail import soft_scan_profile_available

            if not soft_scan_profile_available():
                raise ValueError("Prepare and qualify the local scanned soft-body profile first.")
        if value["mode"] == "soft-toy-local":
            from .scanned_room_detail import local_soft_scan_profile_available

            if not local_soft_scan_profile_available():
                raise ValueError("Prepare and qualify the local indentation profile first.")
        checkout = self.jobs.checkout
        runner = checkout / "scripts/open-material-physics.sh" if checkout else None
        python = Path(
            os.environ.get(
                "ROBOSCENARIO_MATERIAL_PYTHON",
                str(checkout.parent / "robogogogo/runs/workbench/.venv-genesis/bin/python")
                if checkout
                else "",
            )
        )
        if (
            runner is None
            or not runner.is_file()
            or not python.is_file()
            or not os.access(python, os.X_OK)
        ):
            raise ValueError("The material physics launcher is unavailable.")
        return self._launch(runner, 37, value)

    def update(self, session, value):
        valid = isinstance(value, dict) and (
            value
            in (
                {"action": "frame"},
                {"action": "reset"},
                {"action": "grip"},
                {"action": "release"},
                {"action": "detail"},
            )
            or (set(value) == {"camera"} and value["camera"] in ("scene", "material"))
            or (
                set(value) == {"steps"}
                and type(value["steps"]) is int
                and 1 <= value["steps"] <= 10
            )
            or (
                set(value) == {"target"}
                and type(value["target"]) in (int, float)
                and math.isfinite(value["target"])
                and 0 <= value["target"] <= 2.1
            )
        )
        if not valid:
            raise ValueError("Choose a valid material physics control.")
        return self._update(session, value)


def install_material_routes(app, jobs):
    from fastapi import HTTPException
    from fastapi.responses import HTMLResponse

    live = LiveMaterials(jobs)

    @app.get("/materials", response_class=HTMLResponse)
    def page():
        return files("roboscenario").joinpath("materials-web.html").read_text()

    @app.post("/api/materials/interaction", status_code=201)
    def start(value: dict):
        try:
            if any(
                j["status"] in ("queued", "preparing", "running", "stopping") for j in jobs.list()
            ):
                raise LiveKitchenBusy("Stop the active run before opening material physics.")
            return live.start(value)
        except LiveKitchenBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/materials/interaction/{session}")
    def update(session: str, value: dict):
        try:
            return live.update(session, value)
        except KeyError as exc:
            raise HTTPException(404, "Material view ended. Open it again.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/materials/interaction/{session}/stop", status_code=204)
    def stop(session: str):
        live.stop(session)

    return live
