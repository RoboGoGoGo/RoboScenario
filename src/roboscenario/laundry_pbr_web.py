"""Staged native laundry worker and detailed renderer resources."""

import json
from pathlib import Path

from .kitchen_web import native_room_runner
from .laundry_model import SEEDS
from .laundry_rover_web import LiveLaundryRover


class LivePBRLaundry(LiveLaundryRover):
    log_name = "laundry-pbr-view.log"

    def __init__(self,jobs,*,qualified=True):
        super().__init__(jobs,qualified=qualified)

    def start(self,value):
        if (
            not isinstance(value,dict) or set(value)-{"seed","layout"}
            or type(value.get("seed")) is not int or value["seed"] not in SEEDS
            or value.get("layout","rover")!="rover"
        ):
            raise ValueError("Choose the current laundry and a listed seed")
        if self.qualified:
            from .laundry_pbr_release import verify

            verify()
        runner = native_room_runner(self.jobs.checkout,"open-laundry-pbr.sh")
        if runner is None:
            raise ValueError("The staged detailed laundry worker is unavailable")
        return self._launch(runner,value["seed"],{"action":"frame"},extra_args=("--current",) if self.qualified else ())


def current_rover_session(jobs):
    from .laundry_pbr_release import RELEASE
    from .rover_optics_web import current_rover_session as parent

    return LivePBRLaundry(jobs) if RELEASE.is_file() else parent(jobs)


def current_rover_available(scene_sha256=None):
    from . import laundry_pbr_release
    from .rover_optics_web import current_rover_available as parent

    return laundry_pbr_release.available(scene_sha256) if laundry_pbr_release.RELEASE.is_file() else parent(scene_sha256)


def frontend_tags():
    return '<script type="importmap">{"imports":{"three":"/pbr/vendor/build/three.module.js","three/addons/":"/pbr/vendor/examples/jsm/"}}</script><script src="/pbr/laundry-addon.js" defer></script>'


def install_assets(app,checkout,artifact):
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    checkout,artifact = Path(checkout),Path(artifact)
    vendor = checkout / "runs/room-renderer/node_modules/three"
    package = json.loads((vendor / "package.json").read_text())
    if package["version"]!="0.187.0":
        raise ValueError("Use the independently qualified room renderer package")
    app.mount("/pbr/vendor",StaticFiles(directory=vendor))
    app.mount("/pbr/laundry-assets",StaticFiles(directory=artifact))

    @app.get("/pbr/workspace.js")
    def renderer():
        return FileResponse(checkout / "src/roboscenario/workspace-pbr.js",media_type="text/javascript")

    @app.get("/pbr/laundry-addon.js")
    def addon():
        return FileResponse(checkout / "src/roboscenario/laundry-pbr-web.js",media_type="text/javascript")
