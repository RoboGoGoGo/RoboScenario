"""Scene-camera requests share the manual session's existing command lock."""

from pathlib import Path

from .room_camera import validate_camera


def install_room_camera(app, sessions):
    from fastapi import HTTPException

    for kind, live in sessions.items():
        runner = Path(__file__).resolve().parents[2] / "scripts/open-room-camera.sh"
        if runner.is_file():
            _wrap_launcher(live, kind, runner)

    @app.post("/api/{kind}/camera/{session}")
    def camera(kind: str, session: str, value: dict):
        if kind not in sessions:
            raise HTTPException(404, "Choose a household room.")
        try:
            return sessions[kind]._update(session, {"camera_pose": validate_camera(value)})
        except KeyError as error:
            raise HTTPException(404, "Live view ended. Open it again.") from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error


def _wrap_launcher(live, kind, runner):
    launch = live._launch

    def with_camera(original_runner, seed, selection, *, extra_args=()):
        if Path(original_runner).name in {
            "open-living-pbr-manual.sh",
            "open-bedroom-pbr-manual.sh",
            "open-laundry-pbr-manual.sh",
        }:
            return launch(runner, seed, selection, extra_args=(*extra_args, "--room", kind))
        return launch(original_runner, seed, selection, extra_args=extra_args)

    live._launch = with_camera
