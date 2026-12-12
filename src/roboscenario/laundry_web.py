"""Browser integration for the Linen & Clay native room."""

import hashlib
import json
import threading

from .current_rooms import current_laundry
from .kitchen_live import LiveKitchenBusy, NativeRoomSession
from .kitchen_web import native_room_runner
from .laundry_assets import FIXTURES, STOCK
from .laundry_detail import SOURCE_LABELS
from .laundry_model import ACTIONS, NAME, SEEDS, VIEWS


def current_scene():
    from . import laundry_current, laundry_latched_release

    if laundry_latched_release.RELEASE.is_file():
        from .laundry_latched_scene import resolve_latched_room

        laundry_latched_release.verify()
        return resolve_latched_room()

    if not laundry_current.RELEASE.is_file():
        return None
    if not laundry_current.available():
        raise ValueError("The current laundry qualification is unavailable.")
    return laundry_current.resolve_room()


def laundry_runner(checkout):
    from .laundry_pbr_release import RELEASE as pbr_release

    if pbr_release.is_file():
        return native_room_runner(checkout,"open-laundry-pbr-manual.sh")
    from .laundry_latched_release import RELEASE

    if RELEASE.is_file():
        return native_room_runner(checkout, "open-laundry-latched.sh")
    return native_room_runner(checkout, "open-laundry-room.sh")


def preview_file(checkout, view, layout=None, identity=None):
    if checkout is None or view not in VIEWS:
        return None
    from .room_layout import laundry_scene_xml

    if identity is None:
        scene = current_scene()
        identity = hashlib.sha256(
            (scene.xml if scene else laundry_scene_xml(layout)).encode()
        ).hexdigest()
    folder = checkout / "runs" / f"laundry-assets-preview-{identity[:16]}"
    path = folder / f"{view}.png"
    receipt = folder / "summary.json"
    if not path.is_file() or path.is_symlink() or not receipt.is_file() or receipt.is_symlink():
        return None
    try:
        saved = json.loads(receipt.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get("model_sha256") != identity:
        return None
    return path


class LiveLaundry(NativeRoomSession):
    def __init__(self, jobs, *, server_rendered=False):
        from .laundry_pbr_web import current_rover_session

        super().__init__(jobs)
        self.mode_lock = threading.RLock()
        self.server_rendered = server_rendered
        if server_rendered:
            from .room_server_web import ServerRobotSession

            self.robot_view = ServerRobotSession(jobs, "laundry")
        else:
            self.robot_view = current_rover_session(jobs)

    def close(self):
        self.robot_view.close()
        super().close()

    def _call(self, command, *, timeout=40):
        return super()._call(
            command, timeout=max(timeout, 120) if command == {"action": "detail"} else timeout
        )

    room_label = "laundry room"
    log_name = "laundry-interaction.log"

    def start(self, value):
        if not isinstance(value, dict) or set(value) - {"seed", "view", "layout"}:
            raise ValueError("Choose a listed laundry seed and camera.")
        seed = value.get("seed")
        view = value.get("view", "overview")
        if type(seed) is not int or seed not in SEEDS:
            raise ValueError("Choose a listed laundry-room seed.")
        if not isinstance(view, str) or view not in VIEWS:
            raise ValueError("Choose a listed laundry camera.")
        layout = current_laundry(value.get("layout"))
        current_scene()
        if layout not in (None, "rover"):
            raise ValueError("Choose a supported laundry layout.")
        runner = laundry_runner(self.jobs.checkout)
        if runner is None:
            raise ValueError("This checkout needs the local native MuJoCo runtime.")
        from .laundry_pbr_release import RELEASE as pbr_release

        arguments = (("--layout",layout) if layout else ()) + (("--current",) if pbr_release.is_file() else ())
        return self._launch(runner,seed,{"view":view},extra_args=arguments)

    def update(self, session, value):
        if set(value) == {"view"}:
            valid = isinstance(value["view"], str) and value["view"] in VIEWS
        elif set(value) == {"action"}:
            valid = value["action"] in (*ACTIONS, "pick", "place", "drop", "detail", "frame")
        elif set(value) == {"object"}:
            valid = isinstance(value["object"], str) and value["object"] in {
                row[0] for row in STOCK
            }
        elif set(value) == {"nudge"}:
            coords = value["nudge"]
            valid = (
                isinstance(coords, list)
                and len(coords) == 2
                and all(type(v) in (int, float) and -1 <= v <= 1 for v in coords)
            )
        elif set(value) == {"point"}:
            p = value["point"]
            valid = (
                isinstance(p, list)
                and len(p) == 2
                and all(type(x) in (int, float) and 0 <= x <= 1 for x in p)
            )
        elif set(value) == {"focus"}:
            valid = isinstance(value["focus"], str) and value["focus"] in {
                *(row[0] for row in (*STOCK, *FIXTURES)),
                "washer-drum",
                "dryer-drum",
            }
        elif set(value) == {"fixture", "open"}:
            valid = (
                isinstance(value["fixture"], str)
                and value["fixture"]
                in {*(row[0] for row in FIXTURES if row[3]), "washer-drum", "dryer-drum"}
                and type(value["open"]) is bool
            )
        elif set(value) == {"camera"}:
            valid = value["camera"] in ("left", "right", "up", "down", "near", "far")
        else:
            valid = False
        if not valid:
            raise ValueError("Choose a listed laundry-room command.")
        return self._update(session, value)


def install_laundry_routes(app, jobs, live, *, pbr_release=None):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    from .laundry_rover_web import install_laundry_rover_routes

    install_laundry_rover_routes(app, jobs, live, live.robot_view)
    if pbr_release is not None:
        from .laundry_pbr_release import current_preview

        pbr_preview = current_preview(pbr_release)
    else:
        pbr_preview = None

    from .room_preview import cache_description

    @app.get("/api/laundry")
    @cache_description(live, jobs.checkout, "laundry")
    def laundry_scene(layout: str | None = None):
        from .native_snapshot import detailed_rendering_available
        from .room_layout import laundry_scene_xml

        try:
            layout = current_laundry(layout)
            scene = current_scene()
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        identity = hashlib.sha256(
            (scene.xml if scene else laundry_scene_xml(layout)).encode()
        ).hexdigest()
        extra = {}
        if scene:
            from .laundry_current import scene_summary
            from .laundry_pbr_web import current_rover_available as rover_available
            from .room_server_web import server_native_available

            extra = dict(
                scene_identity=dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile),
                asset_models=scene_summary(scene)["assets"],
                native_backend=scene.profile["native_backend"],
                interaction_scope="The cream towel bends and drapes with native textile physics. Other linen remains rigid. Doors, drawers and drums use native dynamics; the tap lever moves. Flowing water, heat and wash cycles are not simulated.",
                textile_scope="Native towel shell with bounded manual hem forces. Robot textile handling remains unqualified.",
                robot_view_available=(
                    server_native_available(jobs.checkout, "laundry")
                    if live.server_rendered
                    else True if pbr_preview else rover_available(scene.lock()["scene_sha256"])
                ),
            )
            if pbr_preview:
                extra["pbr_preview"] = pbr_preview
        description = {
            "name": NAME,
            "layout": layout or "original",
            "native_model_sha256": identity,
            "current": True,
            "room_dimensions_m": [6.1, 5.4] if layout else [4.1, 3.4],
            "seeds": SEEDS,
            "runtime_ready": laundry_runner(jobs.checkout) is not None,
            "detailed_rendering": detailed_rendering_available(),
            "cloth_robot_url": None if pbr_preview else "/materials?mode=laundry-cloth",
            "assets": [
                {
                    "id": row[0],
                    "name": SOURCE_LABELS.get(row[0], (row[1], row[3]))[0],
                    "station": row[2],
                    "kind": SOURCE_LABELS.get(row[0], (row[1], row[3]))[1],
                }
                for row in STOCK
            ],
            "fixtures": [
                {"id": row[0], "name": row[1], "view": row[2], "joint": row[3]} for row in FIXTURES
            ],
            "views": [
                {
                    "id": key,
                    "label": label,
                    "preview": f"/api/laundry/previews/{key}" + ("?layout=rover" if layout else "")
                    if preview_file(jobs.checkout, key, layout=layout, identity=identity)
                    else None,
                }
                for key, label in VIEWS.items()
            ],
            **extra,
        }
        if scene:
            placements = {
                row["id"]: row for row in scene.provenance["release"].get("object_placements", [])
            }
            textile_ids = {row["id"] for row in scene.provenance["release"].get("cloth", [])}
            for row in description["assets"]:
                if row["id"] in placements:
                    row["station"] = placements[row["id"]].get("station", row["station"])
                if row["id"] in textile_ids:
                    row.update(name="Blue terry towel", kind="deformable-textile")
            description["fixtures"].extend(
                dict(
                    id=name + "-drum",
                    name=name.title() + " drum",
                    view="transfer",
                    joint=None,
                    switch=True,
                    open_label="Spin",
                    close_label="Stop",
                )
                for name in ("washer", "dryer")
            )
        return description

    @app.get("/api/laundry/scene")
    def laundry_scene_pack():
        try:
            scene = current_scene()
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if scene is None:
            raise HTTPException(404, "The current CAD laundry release is not installed.")
        from .platform import Registry

        return dict(
            catalog=Registry([scene.provider()]).catalog(), lock=scene.lock(), recording=False
        )

    @app.get("/api/laundry/previews/{view}")
    def laundry_preview(view: str, layout: str | None = None):
        try:
            layout = current_laundry(layout)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        path = preview_file(jobs.checkout, view, layout=layout)
        if path is None:
            raise HTTPException(404, "Saved laundry camera view not found.")
        return FileResponse(path, media_type="image/png")

    @app.post("/api/laundry/interaction", status_code=201)
    def start_laundry(value: dict):
        try:
            with live.mode_lock:
                if live.robot_view.session:
                    raise LiveKitchenBusy("End robot view before starting manual live view")
                return live.start(value)
        except LiveKitchenBusy as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/laundry/interaction/{session}")
    def update_laundry(session: str, value: dict):
        try:
            return live.update(session, value)
        except KeyError as error:
            raise HTTPException(404, "The laundry session ended. Start live view again.") from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/laundry/interaction/{session}/stop", status_code=204)
    def stop_laundry(session: str):
        live.stop(session)
