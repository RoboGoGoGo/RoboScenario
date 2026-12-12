"""Local browser sessions and verified previews for the household rooms."""

import hashlib
import json
import os
import threading
from importlib.resources import files
from pathlib import Path

from .cad_room import LAYOUT as CAD_LAYOUT
from .current_rooms import current_room
from .domestic_model import ROOMS, build
from .furniture_room import validate_live_layout
from .household_cleanup_trials import revision as cleanup_revision
from .household_robot import revision
from .household_tasks import TRIALS
from .kitchen_live import LiveKitchenBusy, NativeRoomSession
from .kitchen_web import native_room_runner
from .room_detail import detailed_fixture_names, detailed_room_xml
from .scanned_room_detail import scanned_toy_profile_available
from .source_pillow_detail import source_pillow_profile_available
from .storage_scene import LAYOUT


def resolve_current_scene(*args, **kwargs):
    from .bedroom_current_materials import resolve_domestic

    return resolve_domestic(*args, **kwargs)


def preview_folder(checkout, kind, layout=None, assets="authored"):
    if checkout is None:
        return None
    xml, _ = build(kind)
    xml = detailed_room_xml(
        xml, kind, source_pillows=kind == "living-room" and source_pillow_profile_available()
    )
    if layout and layout not in (LAYOUT, CAD_LAYOUT):
        from .room_layout import apply_layout

        xml, _ = apply_layout(xml, kind, layout)
    if assets == "scanned" or layout in (LAYOUT, CAD_LAYOUT):
        xml = resolve_current_scene(
            kind,
            toys=assets,
            source_pillows=kind == "living-room" and source_pillow_profile_available(),
            layout=layout,
        ).xml
    identity = hashlib.sha256(xml.encode()).hexdigest()
    return verified_preview_folder(checkout, kind, identity)


def verified_preview_folder(checkout, kind, identity):
    if checkout is None:
        return None
    path = checkout / "runs" / f"{kind}-preview-{identity[:16]}"
    receipt = path / "summary.json"
    if not receipt.is_file() or receipt.is_symlink():
        return None
    try:
        saved = json.loads(receipt.read_text())
    except (OSError, ValueError):
        return None
    return path if saved.get("model_sha256") == identity and saved.get("passed") else None


def cleanup_preview_folder(checkout):
    """Expose an existing matching recording; never start a simulation to preview."""
    if checkout is None:
        return None
    folder = checkout / "runs/household-mobile-cleanup-rgb-v1"
    receipt = folder / "summary.json"
    try:
        if not receipt.is_file() or receipt.is_symlink():
            return None
        value = json.loads(receipt.read_text())
        if (
            value.get("task_revision") != cleanup_revision()
            or value.get("passed") is not True
            or value.get("source_changed") is not False
            or value.get("policy") != "scripted"
            or len(value.get("results", [])) != 6
            or value.get("camera_samples", 0) < 1
        ):
            return None
        if not all(
            (folder / name).is_file() and not (folder / name).is_symlink()
            for name in ("robot.gif", "current.jpg")
        ):
            return None
        return folder
    except (OSError, ValueError):
        return None


class LiveDomestic(NativeRoomSession):
    def _call(self, command, *, timeout=40):
        if getattr(self, "native_materials", False) and (
            command.get("action") in ("pick", "place", "drop")
            or "nudge" in command
            or "point" in command
        ):
            timeout = max(timeout, 180)
        return super()._call(
            command, timeout=max(timeout, 120) if command == {"action": "detail"} else timeout
        )

    def __init__(self, jobs, kind, *, server_rendered=False):
        super().__init__(jobs)
        self.kind = kind
        self.spec = ROOMS[kind]
        self.room_label = kind.replace("-", " ")
        self.log_name = kind + "-interaction.log"
        self.mode_lock = threading.RLock()
        self.source_fixtures = []
        self.pbr_release = self.pbr_preview = None
        self.server_rendered = server_rendered
        if server_rendered:
            from .room_server_web import ServerRobotSession

            self.robot_view = ServerRobotSession(jobs, kind)
            return
        if kind == "living-room":
            from . import living_pbr_release as pbr_release
            from .living_pbr_web import current_rover_session
        else:
            from . import bedroom_pbr_release as pbr_release
            from .bedroom_pbr_web import current_rover_session

        self.robot_view = current_rover_session(jobs)
        if jobs.checkout is not None and pbr_release.RELEASE.is_file():
            self.pbr_release = pbr_release.verify()
            self.pbr_preview = pbr_release.current_preview(self.pbr_release)

    def close(self):
        if self.robot_view is not None:
            self.robot_view.close()
        super().close()

    def start(self, value):
        if not isinstance(value, dict) or set(value) - {"seed", "view", "assets", "layout"}:
            raise ValueError("Choose a room seed and camera.")
        if type(value.get("seed")) is not int or value["seed"] not in self.spec["seeds"]:
            raise ValueError("Choose a listed room seed.")
        view = value.get("view", "overview")
        if not isinstance(view, str) or view not in self.spec["views"]:
            raise ValueError("Choose a listed room camera.")
        assets = value.get("assets", "authored")
        if assets not in ("authored", "scanned") or (
            self.kind != "living-room" and assets != "authored"
        ):
            raise ValueError("Choose a supported room asset profile.")
        if assets == "scanned" and not scanned_toy_profile_available():
            raise ValueError("The qualified local scanned-toy profile is unavailable.")
        layout, assets = current_room(self.kind, value.get("layout"), assets)
        validate_live_layout(self.kind, layout)
        from .storage_scene import fixture_metadata

        source_fixtures = fixture_metadata() if layout == LAYOUT else []
        if layout == CAD_LAYOUT:
            resolved = resolve_current_scene("bedroom", layout=layout)
            source_fixtures = resolved.provenance["cad_fixtures"]
            self.native_materials = resolved.profile.get("native_backend") == "mujoco-4.1.0"
        script = "open-bedroom-current.sh" if layout == CAD_LAYOUT else "open-" + self.kind + ".sh"
        if self.pbr_release is not None:
            script = "open-living-pbr-manual.sh" if self.kind == "living-room" else "open-bedroom-pbr-manual.sh"
        runner = native_room_runner(self.jobs.checkout, script)
        if runner is None:
            raise ValueError("The native MuJoCo environment is not available.")
        extra = ("--layout", layout) if layout else ()
        if self.pbr_release is not None:
            extra += ("--current",)
        if assets == "scanned":
            extra += ("--assets", assets)
        if extra:
            reply = self._launch(runner, value["seed"], {"view": view}, extra_args=extra)
        else:
            reply = self._launch(runner, value["seed"], {"view": view})
        self.source_fixtures = source_fixtures
        return reply

    def update(self, session, value):
        if not isinstance(value, dict):
            raise ValueError("Choose a room command.")
        valid = False
        if set(value) == {"view"}:
            valid = isinstance(value["view"], str) and value["view"] in self.spec["views"]
        elif set(value) == {"action"}:
            valid = isinstance(value["action"], str) and value["action"] in (
                "reset",
                "pick",
                "place",
                "drop",
                "put-away",
                "detail",
                "frame",
            )
        elif set(value) in ({"object"}, {"focus"}):
            _, fixtures = build(self.kind)
            valid = any(
                next(iter(value.values())) == s["id"]
                for s in [*self.spec["props"], *fixtures, *self.source_fixtures]
            )
        elif set(value) == {"fixture", "open"}:
            _, fixtures = build(self.kind)
            keys = {
                s["id"] for s in [*fixtures, *self.source_fixtures] if s["joint"] or s.get("switch")
            } | {s["id"] for s in self.spec["props"] if s.get("switch")}
            valid = (
                isinstance(value["fixture"], str)
                and value["fixture"] in keys
                and type(value["open"]) is bool
            )
        elif set(value) in ({"point"}, {"nudge"}):
            key, p = next(iter(value.items()))
            low = 0 if key == "point" else -1
            valid = (
                isinstance(p, list)
                and len(p) == 2
                and all(type(x) in (int, float) and low <= x <= 1 for x in p)
            )
        elif set(value) == {"camera"}:
            valid = isinstance(value["camera"], str) and value["camera"] in (
                "left",
                "right",
                "up",
                "down",
                "near",
                "far",
            )
        if not valid:
            raise ValueError("Choose a listed room command.")
        reply = self._update(session, value)
        if "fixture" in value and value["fixture"] in reply.get("fixture_states", {}):
            fraction = reply["fixture_states"][value["fixture"]]
            reached = fraction > 0.90 if value["open"] else fraction < 0.04
            reply["fixture_motion"] = dict(
                fixture=value["fixture"],
                requested_open=value["open"],
                open_fraction=fraction,
                target_reached=reached,
            )
            if not reached and not reply.get("simulation_running"):
                reply["message"] = (
                    f"Stopped at {fraction:.0%} open. Clear the opening and try again."
                )
        return reply


def install_domestic_routes(app, jobs, live):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse, HTMLResponse

    kind, spec = live.kind, live.spec
    base = "/api/" + kind
    if live.pbr_release is not None:
        if kind == "living-room":
            from .living_pbr_release import ROOT
            from .living_pbr_web import install_assets
        else:
            from .bedroom_pbr_release import ROOT
            from .bedroom_pbr_web import install_assets

        install_assets(app,jobs.checkout,ROOT/live.pbr_release["artifact"]["path"])
    if live.robot_view is not None:
        if kind == "bedroom":
            from .material_rover_web import install_material_rover_routes

            install_material_rover_routes(app, jobs, live, live.robot_view)
        else:
            from .household_live_web import install_robot_view_routes

            install_robot_view_routes(app, jobs, live, live.robot_view)

    @app.get("/" + kind, response_class=HTMLResponse)
    def room_page():
        template = files("roboscenario").joinpath("laundry-web.html").read_text()
        template = template.replace('<html lang="en">', f'<html lang="en" data-room="{kind}">')
        template = template.replace("Linen &amp; Clay", spec["name"].replace("&", "&amp;"))
        template = template.replace(
            "Native MuJoCo view of the laundry room", f"Native MuJoCo view of the {live.room_label}"
        )
        template = template.replace(
            "Laundry camera views", live.room_label.title() + " camera views"
        )
        template = template.replace(
            "Laundry fixtures", live.room_label.title() + " fixtures"
        ).replace("Laundry assets", live.room_label.title() + " assets")
        template = template.replace(
            '<a href="/laundry" aria-current="page">Laundry</a>',
            f'<a href="/{kind}" aria-current="page">{live.room_label.title()}</a>',
        )
        if live.pbr_release is not None:
            if kind == "living-room":
                from .living_pbr_web import frontend_tags
            else:
                from .bedroom_pbr_web import frontend_tags

            template = template.replace("</head>",frontend_tags()+"</head>")
        return template

    from .room_preview import cache_description

    @app.get(base)
    @cache_description(live, jobs.checkout, kind)
    def room_scene(assets: str = "authored", layout: str | None = None):
        try:
            layout, assets = current_room(kind, layout, assets)
            validate_live_layout(kind, layout)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if assets not in ("authored", "scanned") or (
            kind != "living-room" and assets != "authored"
        ):
            raise HTTPException(400, "Choose a supported room asset profile.")
        if assets == "scanned" and not scanned_toy_profile_available():
            raise HTTPException(400, "The qualified local scanned-toy profile is unavailable.")
        _, fixtures = build(kind)
        fixtures = detailed_fixture_names(fixtures, kind)
        asset_profile = assets
        assets = []
        source_pillows = kind == "living-room" and source_pillow_profile_available()
        for item in detailed_fixture_names(spec["props"], kind, source_pillows=source_pillows):
            entry = {key: item[key] for key in ("id", "name", "station", "kind")}
            if item.get("switch"):
                entry.update(joint=item["id"], open_label="Turn on", close_label="Turn off")
            if item.get("toy"):
                entry["put_away"] = True
            if item.get("gate"):
                entry["gate"] = item["gate"]
            assets.append(entry)
        if asset_profile == "scanned":
            names = {
                "toy-car": "Scanned baby car",
                "toy-train": "Scanned car-carrier train",
                "robot-toy": "Scanned wooden robot",
                "teddy": "Scanned teddy bear",
            }
            for entry in assets:
                entry["name"] = names.get(entry["id"], entry["name"])
        from .bedroom_current_materials import scene_summary

        resolved = resolve_current_scene(
            kind, toys=asset_profile, source_pillows=source_pillows, layout=layout
        )
        folder = verified_preview_folder(jobs.checkout, kind, hashlib.sha256(resolved.xml.encode()).hexdigest())
        summary = scene_summary(resolved)
        native_materials = "textiles" in resolved.profile
        from .bedroom_pbr_web import current_rover_available as material_rover_available

        if live.server_rendered:
            from .room_server_web import server_native_available

            rover_available = server_native_available(jobs.checkout, kind)
        else:
            rover_available = (
                kind == "living-room"
                or kind == "bedroom"
                and (live.pbr_release is not None or material_rover_available(summary["identity"]["sha256"]))
            )
        if native_materials:
            for item in assets:
                if item["id"] == "wardrobe-linen":
                    item.update(name="Blue wardrobe cotton linen", kind="deformable-textile")
        fixtures += resolved.provenance.get("storage_fixtures", [])
        if layout == CAD_LAYOUT:
            replacements = {f["id"]: f for f in resolved.provenance["cad_fixtures"]}
            fixtures = [
                {**f, **{k: v for k, v in replacements.pop(f["id"], {}).items() if k != "name"}}
                for f in fixtures
            ]
            labels = {
                "desk-drawer": "Desk drawer",
                "bed-drawer-left": "Left under-bed drawer",
                "bed-drawer-right": "Right under-bed drawer",
            }
            fixtures.extend(
                {**f, "name": labels.get(f["id"], f["name"])} for f in replacements.values()
            )
        return dict(
            kind=kind,
            name=spec["name"],
            seeds=spec["seeds"],
            runtime_ready=native_room_runner(jobs.checkout, "open-" + kind + ".sh") is not None,
            detailed_rendering=bool(
                jobs.checkout
                and Path(
                    os.environ.get(
                        "ROBOSCENARIO_DETAIL_LIB", str(jobs.checkout / "runs/detail-renderer/lib")
                    )
                )
                .joinpath("mitsuba")
                .is_dir()
            ),
            assets=assets,
            pbr_preview=live.pbr_preview,
            source_pillows=source_pillows,
            asset_profile=asset_profile,
            layout=layout or "original",
            current=True,
            room_dimensions_m=[6.8, 6.4] if layout else [4.8, 4.6],
            scene_identity=summary["identity"],
            asset_models=summary["assets"],
            fixtures=[
                {
                    k: v
                    for k, v in s.items()
                    if k in ("id", "name", "view", "joint", "switch", "open_label", "close_label")
                }
                for s in fixtures
            ],
            stations=spec["stations"],
            view_stations=spec["view_stations"],
            asset_views={
                s["id"]: next(
                    (
                        v
                        for v, stations in spec["view_stations"].items()
                        if v != "overview" and s["station"] in stations
                    ),
                    "overview",
                )
                for s in spec["props"]
            },
            views=[
                dict(
                    id=k,
                    label="Cabinets and toy chest" if layout == LAYOUT and k == "storage" else v[0],
                    preview=f"{base}/previews/{k}"
                    + (
                        (
                            "?layout="
                            + layout
                            + ("&assets=scanned" if asset_profile == "scanned" else "")
                        )
                        if layout
                        else ("?assets=scanned" if asset_profile == "scanned" else "")
                    )
                    if folder and (folder / f"{k}.png").is_file()
                    else None,
                )
                for k, v in spec["views"].items()
            ],
            task=spec["task"],
            robot_trials=[] if layout == CAD_LAYOUT else TRIALS[kind],
            robot_task_revision=revision(),
            cleanup_available=kind == "living-room",
            robot_view_available=rover_available,
            scanned_toy_view_available=(
                scanned_toy_profile_available() if kind == "living-room" else False
            ),
            robot_view_cameras={
                "front": "rover_front",
                "scene": "play" if kind == "living-room" else "overview",
                "wrist": "robot0_eye_in_hand",
            }
            if rover_available
            else None,
            cleanup_preview=(
                dict(
                    recorded=True,
                    toys=6,
                    playback_speed=5,
                    frame_url=base + "/cleanup-preview/final",
                    recording_url=base + "/cleanup-preview/recording",
                )
                if kind == "living-room" and cleanup_preview_folder(jobs.checkout)
                else None
            ),
            cleanup_task_revision=cleanup_revision() if kind == "living-room" else None,
            scope=(
                "CAD furniture with twelve force-driven storage joints. The blue wardrobe linen bends and drapes; the phone has a native flexible charging lead. Manual handling applies bounded forces. Other fabrics and sleeping surfaces remain rigid. Robot cloth handling and calibrated material properties remain unqualified."
                if native_materials
                else "CAD bed frame, desk, bedside tables, dresser and wardrobe with checked storage motion. Manual controls apply forces. Densities and joint dynamics are authored; sleeping/textile surfaces remain rigid and robot furniture manipulation is unqualified."
                if layout == CAD_LAYOUT
                else "Manual controls assist object movement. Panda trials and mobile cleanup run in fresh scenes. Mobile cleanup starts with the chest open. Fabric deformation is not simulated."
                if kind == "living-room"
                else "Manual asset controls use object forces. Robot trials run a separate scripted Panda from a preset stationary stance; measurements report the selected task's outcome. Fabric deformation is not simulated."
            ),
        )

    @app.post(base + "/robot-trials", status_code=201)
    def start_robot_trial(value: dict):
        try:
            with live.mode_lock:
                if live.session or live.robot_view is not None and live.robot_view.session:
                    raise LiveKitchenBusy("End live view before starting a robot trial.")
                return jobs.submit_household_robot(kind, value)
        except LiveKitchenBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get(base + "/scene")
    def resolved_scene(assets: str = "authored", layout: str | None = None):
        from .platform import Registry

        try:
            layout, assets = current_room(kind, layout, assets)
            validate_live_layout(kind, layout)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        if assets not in ("authored", "scanned") or (
            kind != "living-room" and assets != "authored"
        ):
            raise HTTPException(400, "Choose a supported room asset profile.")
        if assets == "scanned" and not scanned_toy_profile_available():
            raise HTTPException(400, "The qualified local scanned-toy profile is unavailable.")
        scene = resolve_current_scene(
            kind,
            toys=assets,
            source_pillows=kind == "living-room" and source_pillow_profile_available(),
            layout=layout,
        )
        return dict(
            lock=scene.lock(), catalog=Registry([scene.provider()]).catalog(), recording=False
        )

    @app.get(base + "/cleanup-preview/{view}")
    def cleanup_preview(view: str):
        folder = cleanup_preview_folder(jobs.checkout) if kind == "living-room" else None
        names = {"final": ("current.jpg", "image/jpeg"), "recording": ("robot.gif", "image/gif")}
        if folder is None or view not in names:
            raise HTTPException(404, "No matching recorded cleanup preview is available.")
        filename, media_type = names[view]
        return FileResponse(
            folder / filename, media_type=media_type, headers={"Cache-Control": "no-cache"}
        )

    @app.post(base + "/cleanup-trials", status_code=201)
    def start_cleanup_trial(value: dict):
        try:
            with live.mode_lock:
                if live.session or live.robot_view is not None and live.robot_view.session:
                    raise LiveKitchenBusy("End live view before starting mobile cleanup.")
                return jobs.submit_household_cleanup(kind, value)
        except LiveKitchenBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get(base + "/cleanup-trials/{identity}/recording")
    def cleanup_recording(identity: str):
        try:
            job = jobs.get(identity)
            if job.get("kind") != "household-cleanup" or job.get("room") != kind:
                raise KeyError(identity)
            return FileResponse(jobs.file(identity, "robot.gif"), media_type="image/gif")
        except KeyError as exc:
            raise HTTPException(404, "Cleanup recording not found.") from exc

    @app.get(base + "/cleanup-trials/{identity}/frame")
    def cleanup_frame(identity: str):
        try:
            job = jobs.get(identity)
            if job.get("kind") != "household-cleanup" or job.get("room") != kind:
                raise KeyError(identity)
            return FileResponse(
                jobs.file(identity, "robot-frame.jpg"),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(404, "The first cleanup frame is not ready yet.") from exc

    @app.get(base + "/robot-trials/{identity}/recording")
    def robot_recording(identity: str):
        try:
            job = jobs.get(identity)
            if job.get("kind") != "household-robot" or job.get("room") != kind:
                raise KeyError(identity)
            return FileResponse(jobs.file(identity, "robot.gif"), media_type="image/gif")
        except KeyError as exc:
            raise HTTPException(404, "Robot recording not found.") from exc

    @app.get(base + "/robot-trials/{identity}/frame")
    def robot_frame(identity: str):
        try:
            job = jobs.get(identity)
            if job.get("kind") != "household-robot" or job.get("room") != kind:
                raise KeyError(identity)
            return FileResponse(
                jobs.file(identity, "robot-frame.jpg"),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(404, "The first robot frame is not ready yet.") from exc

    @app.get(base + "/previews/{view}")
    def room_preview(view: str, layout: str | None = None, assets: str = "authored"):
        try:
            layout, assets = current_room(kind, layout, assets)
            validate_live_layout(kind, layout)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if assets not in ("authored", "scanned"):
            raise HTTPException(400, "Choose a supported room profile.")
        if assets == "scanned" and (kind != "living-room" or not scanned_toy_profile_available()):
            raise HTTPException(400, "The qualified local scanned-toy profile is unavailable.")
        folder = preview_folder(jobs.checkout, kind, layout=layout, assets=assets)
        if view not in spec["views"] or folder is None:
            raise HTTPException(404, "Saved room camera not found.")
        path = folder / f"{view}.png"
        if not path.is_file() or path.is_symlink():
            raise HTTPException(404, "Saved room camera not found.")
        return FileResponse(path, media_type="image/png")

    @app.post(base + "/interaction", status_code=201)
    def start_room(value: dict):
        try:
            with live.mode_lock:
                if live.robot_view is not None and live.robot_view.session:
                    raise LiveKitchenBusy("End robot view before entering manual live view.")
                if any(
                    j.get("kind") in ("household-robot", "household-cleanup")
                    and j["status"] in {"queued", "preparing", "running", "stopping"}
                    for j in jobs.list()
                ):
                    raise LiveKitchenBusy(
                        "Finish or stop the robot trial before starting live view."
                    )
                return live.start(value)
        except LiveKitchenBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post(base + "/interaction/{session}")
    def update_room(session: str, value: dict):
        try:
            return live.update(session, value)
        except KeyError as exc:
            raise HTTPException(404, "This room session ended. Start live view again.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post(base + "/interaction/{session}/stop", status_code=204)
    def stop_room(session: str):
        live.stop(session)
