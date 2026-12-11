"""Private integration of detailed bedroom observations into its existing UI."""

from .domestic_model import ROOMS
from .kitchen_web import native_room_runner
from .material_rover_web import LiveMaterialRover


class LivePBRBedroom(LiveMaterialRover):
    log_name = "bedroom-pbr-view.log"

    def __init__(self,jobs,*,qualified=True):
        super().__init__(jobs,qualified=qualified)

    def start(self, value):
        if (not isinstance(value, dict) or set(value)-{"seed", "layout", "assets"}
            or type(value.get("seed")) is not int or value["seed"] not in ROOMS["bedroom"]["seeds"]
            or value.get("assets", "authored") != "authored"
            or value.get("layout", "rover-cad-dresser") != "rover-cad-dresser"):
            raise ValueError("Choose the current bedroom and a listed seed")
        if self.qualified:
            from .bedroom_pbr_release import verify

            verify()
        runner = native_room_runner(self.jobs.checkout, "open-bedroom-pbr.sh")
        if runner is None:
            raise ValueError("The staged detailed bedroom worker is unavailable")
        return self._launch(runner, value["seed"], {"action":"frame"},
            extra_args=("--current",) if self.qualified else ())


def current_rover_session(jobs):
    from .bedroom_pbr_release import RELEASE

    return LivePBRBedroom(jobs) if RELEASE.is_file() else LiveMaterialRover(jobs)


def current_rover_available(scene_sha256=None):
    from . import bedroom_pbr_release, material_rover_release

    return bedroom_pbr_release.available(scene_sha256) if bedroom_pbr_release.RELEASE.is_file() else material_rover_release.available(scene_sha256)


def install_assets(app, checkout, artifact):
    import hashlib
    import json

    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from .native_switch_web import install_assets as install_switches

    install_switches(app, checkout, checkout/"runs/bedroom-native-switch-visuals-v2",
        room="bedroom", artifact_sha256=hashlib.sha256((artifact/"manifest.json").read_bytes()).hexdigest())

    vendor = checkout/"runs/room-renderer/node_modules/three"
    if json.loads((vendor/"package.json").read_text())["version"] != "0.187.0":
        raise ValueError("Use the qualified detailed room renderer dependency")
    if not any(getattr(route,"path",None)=="/pbr/vendor" for route in app.routes):
        app.mount("/pbr/vendor",StaticFiles(directory=vendor))
    if not any(getattr(route,"path",None)=="/pbr/workspace.js" for route in app.routes):
        @app.get("/pbr/workspace.js")
        def workspace_renderer():
            return FileResponse(checkout/"src/roboscenario/workspace-pbr.js",media_type="text/javascript")
    app.mount("/pbr/bedroom-assets", StaticFiles(directory=artifact))

    @app.get("/pbr/bedroom-addon.js")
    def addon():
        return FileResponse(checkout/"src/roboscenario/bedroom-pbr-web.js", media_type="text/javascript")

    @app.get("/pbr/native-rods.js")
    def rods():
        return FileResponse(checkout/"src/roboscenario/workspace-native-rods.js", media_type="text/javascript")


def frontend_tags():
    from .native_switch_web import frontend_tags as switch_tags

    return '<script type="importmap">{"imports":{"three":"/pbr/vendor/build/three.module.js","three/addons/":"/pbr/vendor/examples/jsm/"}}</script><script src="/pbr/bedroom-addon.js" defer></script>' + switch_tags()
