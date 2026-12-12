"""Select lightweight server-rendered household pages and isolated native workers."""

import os
import re
from pathlib import Path

from .kitchen_live import NativeRoomSession


def server_rooms_enabled():
    mode = os.environ.get("ROBOSCENARIO_ROOM_RENDERER", "server")
    if mode not in ("server", "browser"):
        raise ValueError("ROBOSCENARIO_ROOM_RENDERER must be server or browser")
    return mode == "server"


def server_room_html(document):
    def script(match):
        opening = match.group().split(">", 1)[0]
        if (
            'type="importmap"' in opening
            or 'src="/pbr/' in opening
            or 'src="/assets/room-camera.js' in opening
            or 'src="/assets/native-switches-web.js' in opening
        ):
            return ""
        return match.group()

    document = re.sub(r"<script\b[^>]*>.*?</script>", script, document, flags=re.DOTALL)
    document = document.replace(
        '<html lang="en"', '<html lang="en" data-room-rendering="server"', 1
    )
    return document.replace(
        "</head>", '<script src="/assets/room-server.js" defer></script></head>'
    )


def wrap_server_launcher(live, room, *, mode, checkout):
    launch = live._launch
    allowed = {
        "open-living-pbr.sh",
        "open-living-pbr-manual.sh",
        "open-room-camera.sh",
        "open-bedroom-pbr.sh",
        "open-bedroom-pbr-manual.sh",
        "open-laundry-pbr.sh",
        "open-laundry-pbr-manual.sh",
        "open-living-room.sh",
        "open-bedroom-current.sh",
    }

    def server_launch(runner, seed, selection, *, extra_args=()):
        if Path(runner).name in allowed:
            return launch(
                Path(checkout) / "scripts/open-server-room.sh",
                seed,
                selection,
                extra_args=(*extra_args, "--room", room, "--mode", mode),
            )
        return launch(runner, seed, selection, extra_args=extra_args)

    live._launch = server_launch


def server_native_available(checkout, room):
    if checkout is None:
        return False
    checkout = Path(checkout)
    workbench = Path(
        os.environ.get(
            "ROBOSCENARIO_NATIVE_WORKBENCH", str(checkout.parent / "robogogogo/runs/workbench")
        )
    )
    engine = ".venv-robocasa" if room == "living-room" else ".venv-genesis"
    python = Path(
        os.environ.get("ROBOSCENARIO_NATIVE_PYTHON", str(workbench / engine / "bin/python"))
    )
    return python.is_file() and (checkout / "scripts/open-server-room.sh").is_file()


class ServerRobotSession(NativeRoomSession):
    """Validate controls normally, checking only the requested native scene at launch."""

    def __init__(self, jobs, room):
        super().__init__(jobs)
        self.kind = room
        self.room_label = room + " robot"
        self.log_name = room + "-server-robot.log"

    def start(self, value):
        from .domestic_model import ROOMS
        from .laundry_model import SEEDS

        allowed = {"seed", "layout"} | ({"assets"} if self.kind != "laundry" else set())
        seeds = SEEDS if self.kind == "laundry" else ROOMS[self.kind]["seeds"]
        layout = {
            "living-room": "rover-source-storage",
            "bedroom": "rover-cad-dresser",
            "laundry": "rover",
        }[self.kind]
        if (
            not isinstance(value, dict)
            or set(value) - allowed
            or type(value.get("seed")) is not int
            or value["seed"] not in seeds
            or value.get("layout") not in (None, "original", "rover", layout)
            or value.get("assets", "authored")
            not in (("authored", "scanned") if self.kind == "living-room" else ("authored",))
        ):
            raise ValueError("Choose a listed current room and seed")
        if not server_native_available(self.jobs.checkout, self.kind):
            raise ValueError("Prepare the room's native runtime before opening its server view")
        return self._launch(
            Path(self.jobs.checkout) / "scripts/open-server-room.sh",
            value["seed"],
            {"action": "frame"},
            extra_args=("--room", self.kind, "--mode", "robot", "--current"),
        )

    def update(self, session, value):
        from .room_camera import validate_camera

        if isinstance(value, dict) and set(value) == {"camera_pose"}:
            return self._update(session, {"camera_pose": validate_camera(value["camera_pose"])})
        if self.kind == "living-room":
            from .household_live_web import LiveHouseholdRobot as Controls
        elif self.kind == "bedroom":
            from .material_rover_web import LiveMaterialRover as Controls
        else:
            from .laundry_rover_web import LiveLaundryRover as Controls
        return Controls.update(self, session, value)


def install_server_rooms(app, jobs, rooms):
    from fastapi.responses import FileResponse

    if not server_rooms_enabled():
        return False
    for room, live in rooms.items():
        if jobs.checkout is not None:
            wrap_server_launcher(live, room, mode="manual", checkout=jobs.checkout)
            if live.robot_view is not None:
                wrap_server_launcher(live.robot_view, room, mode="robot", checkout=jobs.checkout)
                wrap_server_camera_controls(live.robot_view)

    @app.get("/assets/room-server.js")
    def server_client():
        return FileResponse(
            Path(__file__).with_name("room-server.js"),
            media_type="text/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    return True


def wrap_server_camera_controls(live):
    from .room_camera import validate_camera

    update = live.update

    def server_update(session, value):
        if isinstance(value, dict) and set(value) == {"camera_pose"}:
            return live._update(session, {"camera_pose": validate_camera(value["camera_pose"])})
        return update(session, value)

    live.update = server_update
