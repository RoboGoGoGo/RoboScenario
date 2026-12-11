"""Staged detailed living-room session adapter for the existing room UI."""

from pathlib import Path

from .current_rooms import current_room
from .domestic_model import ROOMS
from .household_live_web import LiveHouseholdRobot
from .kitchen_web import native_room_runner

ARTIFACT = Path(__file__).resolve().parents[2]/"runs/native-pbr-living-architecture-tangent-v1/scene"


class LivePBRLiving(LiveHouseholdRobot):
    log_name = "living-pbr-view.log"

    def __init__(self,jobs,*,qualified=True):
        super().__init__(jobs)
        self.qualified = qualified

    def start(self,value):
        if (not isinstance(value,dict) or set(value)-{"seed","assets","layout"}
            or type(value.get("seed")) is not int or value["seed"] not in ROOMS["living-room"]["seeds"]):
            raise ValueError("Choose a current living room and listed seed")
        layout,assets = current_room("living-room",value.get("layout"),value.get("assets","authored"))
        if layout!="rover-source-storage" or assets!="scanned":
            raise ValueError("Choose the current living-room assets and layout")
        if self.qualified:
            from .living_pbr_release import verify

            verify()
        runner = native_room_runner(self.jobs.checkout,"open-living-pbr.sh")
        if runner is None:
            raise ValueError("The detailed living-room native worker is unavailable")
        return self._launch(runner,value["seed"],{"action":"frame"},
            extra_args=("--current",) if self.qualified else ())


def current_rover_session(jobs):
    from . import household_live_web, living_pbr_release

    return LivePBRLiving(jobs) if living_pbr_release.RELEASE.is_file() else household_live_web.LiveHouseholdRobot(jobs)


def current_rover_available(scene_sha256=None):
    from . import living_pbr_release

    return living_pbr_release.available(scene_sha256) if living_pbr_release.RELEASE.is_file() else True


def frontend_tags():
    from .native_switch_web import frontend_tags as switch_tags

    return '<script type="importmap">{"imports":{"three":"/pbr/vendor/build/three.module.js","three/addons/":"/pbr/vendor/examples/jsm/"}}</script><script src="/pbr/living-addon.js" defer></script>' + switch_tags()


def install_assets(app,checkout,artifact=None):
    import hashlib

    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from .native_switch_web import install_assets as install_switches

    if artifact is not None and artifact.resolve() != ARTIFACT.resolve():
        raise ValueError("Use the current qualified living-room artifact")
    install_switches(app, checkout, checkout/"runs/living-native-switch-visuals-v2",
        room="living-room", artifact_sha256=hashlib.sha256((ARTIFACT/"manifest.json").read_bytes()).hexdigest())
    app.mount("/pbr/living-assets",StaticFiles(directory=ARTIFACT))

    @app.get("/pbr/living-addon.js")
    def addon():
        return FileResponse(checkout/"src/roboscenario/living-pbr-web.js",media_type="text/javascript")

    @app.get("/pbr/native-bindings.js")
    def bindings():
        return FileResponse(checkout/"src/roboscenario/workspace-native-bindings.js",media_type="text/javascript")

    @app.get("/pbr/gpu-queue.js")
    def gpu_queue():
        return FileResponse(checkout/"src/roboscenario/workspace-gpu-queue.js",media_type="text/javascript")
