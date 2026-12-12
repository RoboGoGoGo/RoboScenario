"""Small local workspace: choose a recipe, generate data, inspect your results."""

import http.client
import json
import os
import socket
import sys
import threading
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlencode

from .kitchen_live import LiveKitchen, LiveKitchenBusy
from .kitchen_parts import DEFAULT_PART
from .workspace import Workspace

API_REVISION = "roboscenario-platform-v72"


def create_app(workspace, *, checkout=None, server_instance=None):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    from .domestic_web import LiveDomestic, install_domestic_routes
    from .laundry_pbr_web import current_rover_available as laundry_rover_available
    from .laundry_web import LiveLaundry, install_laundry_routes
    from .material_web import install_material_routes
    from .room_server_web import server_native_available, server_rooms_enabled

    server_room_mode = server_rooms_enabled()

    if not files("robogogogo").joinpath("design/base.css").is_file():
        raise ValueError(
            "RoboGoGoGo's shared UI assets are missing. Relaunch ./roboscenario "
            "from the updated checkout to refresh its managed dependencies."
        )
    jobs = Workspace(workspace, checkout=checkout)
    live_kitchen = LiveKitchen(jobs)
    live_laundry = LiveLaundry(jobs, server_rendered=server_room_mode)
    live_rooms = [
        LiveDomestic(jobs, kind, server_rendered=server_room_mode)
        for kind in ("living-room", "bedroom")
    ]
    from .room_camera_web import install_room_camera
    # /api/app is also the managed server readiness probe (three-second
    # timeout). Resolve the installed asset capability once at startup;
    # scene entry still verifies the exact release before launching a worker.
    laundry_rover_ready = (
        server_native_available(checkout, "laundry")
        if server_room_mode else laundry_rover_available()
    )
    from . import laundry_pbr_release

    pbr_release = None
    if (not server_room_mode and checkout is not None
        and laundry_pbr_release.RELEASE.is_file() and laundry_rover_ready):
        pbr_release = laundry_pbr_release.verify()

    @asynccontextmanager
    async def lifespan(app):
        from .room_preview import warm_descriptions

        stopped = threading.Event()
        if server_room_mode and checkout and server_instance:
            threading.Thread(
                target=warm_descriptions, args=([*live_rooms, live_laundry], stopped),
                daemon=True, name="room-previews",
            ).start()
        yield
        stopped.set()
        live_kitchen.close()
        live_laundry.close()
        for room in live_rooms:
            room.close()
        live_materials.close()
        jobs.close()

    app = FastAPI(
        title="RoboScenario",
        lifespan=lifespan,
        telemetry={
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
            "auto_configure": False,
        },
    )
    app.state.jobs = jobs
    from .room_observation_web import install_room_observation_routes

    install_room_observation_routes(app, jobs)
    from .room_reconstruction_web import install_room_reconstruction_routes

    install_room_reconstruction_routes(app, jobs)
    install_room_camera(app, {"laundry": live_laundry, **{room.kind: room for room in live_rooms}})
    live_materials = install_material_routes(app, jobs)
    install_laundry_routes(app, jobs, live_laundry,pbr_release=pbr_release)
    if pbr_release is not None:
        from .laundry_pbr_web import install_assets

        install_assets(app,checkout,laundry_pbr_release.ROOT/pbr_release["artifact"]["path"])
    for room in live_rooms:
        install_domestic_routes(app, jobs, room)
    from .room_server_web import install_server_rooms, server_room_html

    server_room_views = install_server_rooms(
        app, jobs, {"laundry": live_laundry, **{room.kind: room for room in live_rooms}}
    )
    if server_room_views:
        @app.get("/api/{room}/saved/{view}")
        def saved_preview(room: str, view: str):
            from .room_preview import saved_view

            path = saved_view(jobs.checkout, room, view)
            if path is None:
                raise HTTPException(404, "Saved room view unavailable.")
            return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    {"detail": "Use the local RoboScenario page to start or stop runs"},
                    status_code=403,
                )
        response = await call_next(request)
        if request.url.path in ("/living-room", "/bedroom", "/laundry") and response.status_code == 200:
            from fastapi.responses import HTMLResponse

            payload = b"".join([block async for block in response.body_iterator]).decode()
            if server_room_views:
                from .room_preview import show_overview

                payload = show_overview(server_room_html(payload), jobs.checkout, request.url.path[1:])
            elif 'type="importmap"' in payload:
                payload = payload.replace(
                    "</head>", '<script type="module" src="/assets/room-camera.js"></script></head>'
                )
            headers = {k: v for k, v in response.headers.items() if k not in ("content-length", "content-type")}
            response = HTMLResponse(payload, headers=headers)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home(run: str | None = None):
        if run is not None:
            return RedirectResponse("/lab?" + urlencode({"run": run}))
        return files("roboscenario").joinpath("home.html").read_text()

    @app.get("/lab", response_class=HTMLResponse)
    def lab():
        return files("roboscenario").joinpath("web.html").read_text()

    @app.get("/kitchen", response_class=HTMLResponse)
    def kitchen():
        return files("roboscenario").joinpath("kitchen-web.html").read_text()

    @app.get("/laundry", response_class=HTMLResponse)
    def laundry():
        template = files("roboscenario").joinpath("laundry-web.html").read_text()
        template = template.replace(
            "</head>", '<script src="/assets/laundry-rover-web.js?v=1" defer></script>\n</head>'
        )
        if pbr_release is not None:
            from .laundry_pbr_web import frontend_tags

            template = template.replace("</head>",frontend_tags()+"</head>")
        return template

    @app.get("/assets/design/{name:path}")
    def design_asset(name: str):
        from fastapi.responses import Response

        root = files("robogogogo").joinpath("design")
        allowed = {"base.css", "fonts.json"}
        allowed.update(
            "fonts/" + item.name
            for item in root.joinpath("fonts").iterdir()
            if item.name.endswith((".woff2", "-OFL.txt"))
        )
        if name not in allowed:
            raise HTTPException(404, "Design asset not found")
        asset = root.joinpath(*name.split("/"))
        media = (
            "text/css"
            if name.endswith(".css")
            else "font/woff2"
            if name.endswith(".woff2")
            else "text/plain"
        )
        return Response(asset.read_bytes(), media_type=media, headers={"Cache-Control": "no-cache"})

    @app.get("/assets/{name}")
    def composer_asset(name: str):
        from fastapi.responses import Response

        if name not in (
            "composer.js",
            "composer.css",
            "component-editor.js",
            "kitchen-web.js",
            "kitchen-web.css",
            "laundry-web.js",
            "laundry-rover-web.js",
            "materials-web.js",
            "room-camera.js",
            "room-context-menu.js",
        ):
            raise HTTPException(404, "Asset not found")
        return Response(
            files("roboscenario").joinpath(name).read_bytes(),
            media_type="text/javascript" if name.endswith(".js") else "text/css",
        )

    @app.get("/favicon.svg")
    def favicon():
        from fastapi.responses import Response

        return Response(
            files("robogogogo").joinpath("web/favicon.svg").read_bytes(), media_type="image/svg+xml"
        )

    @app.get("/api/app")
    def identity():
        from .garment_profile import available as sewn_garment_available
        from .scanned_room_detail import (
            local_soft_scan_profile_available,
            soft_scan_profile_available,
        )

        return {
            "product": "roboscenario",
            "workspace": str(Path(workspace).resolve()),
            "api_revision": API_REVISION,
            "room_rendering": "server" if server_room_views else "browser",
            "material_detailed_snapshots": True,
            "material_camera_controls": True,
            "material_panda_cloth": True,
            "material_laundry_cloth": True,
            "material_sewn_garment": sewn_garment_available(),
            "laundry_rover": laundry_rover_ready,
            "material_soft_toy": soft_scan_profile_available(),
            "material_soft_toy_local": local_soft_scan_profile_available(),
            **(
                {"server_instance": server_instance, "server_pid": os.getpid()}
                if server_instance is not None
                else {}
            ),
        }

    @app.get("/api/catalog")
    def scene_catalog():
        from .catalog import catalog

        return catalog()

    @app.get("/api/components")
    def components():
        from .platform import get_registry

        return get_registry().catalog()

    @app.post("/api/compositions/resolve")
    def resolve_composition(value: dict):
        from .platform import get_registry
        from .scenario import Scenario

        try:
            resolved = get_registry().resolve(
                value["composition"], expected_lock=value.get("resolution_lock")
            )
            scenario = Scenario(
                composition=resolved.composition,
                max_steps=value.get("max_steps", 1600),
                camera_size=value.get("camera_size", 256),
            )
            return dict(
                composition=resolved.composition,
                resolution_lock=resolved.lock(),
                task_config=scenario.task_config().to_dict(),
                runtime=scenario.runtime,
            )
        except (ValueError, TypeError, KeyError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/compositions/author")
    def author_composition(value: dict):
        from .authoring import build_scenario

        try:
            scenario = build_scenario(value)
            if scenario.composition is None:
                raise ValueError("Choose component-based authoring")
            return dict(job=scenario.to_dict(), task_config=scenario.task_config().to_dict())
        except (ValueError, TypeError, KeyError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/program/validate")
    def validate_program(value: dict):
        from .composition import Program

        try:
            program = Program(value)
            return {
                "program": program.to_dict(),
                "instruction": program.instruction,
                "placement_slots": program.destinations,
                "steps": len(program.value["steps"]),
            }
        except (ValueError, TypeError, KeyError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/world/validate")
    def validate_world(value: dict):
        from .world import World

        try:
            return {"world": World.from_dict(value).to_dict()}
        except (ValueError, TypeError) as error:
            raise HTTPException(400, str(error)) from error

    @app.get("/api/runs")
    def runs():
        return {"runs": [job for job in jobs.list() if job.get("kind") != "kitchen"]}

    @app.get("/api/kitchen")
    def kitchen_scene():
        from .kitchen_web import scene_payload

        return scene_payload(jobs)

    @app.post("/api/kitchen/interaction", status_code=201)
    def start_kitchen_interaction(value: dict):
        try:
            if "seed" not in value:
                raise ValueError("Choose a scene seed.")
            selection = {key: item for key, item in value.items() if key != "seed"}
            return live_kitchen.start(value["seed"], selection or {"part": DEFAULT_PART})
        except LiveKitchenBusy as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/kitchen/interaction/{session}")
    def update_kitchen_interaction(session: str, value: dict):
        try:
            return live_kitchen.update(session, value)
        except KeyError as error:
            raise HTTPException(
                404, "The live session ended. Open it again to continue."
            ) from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/kitchen/interaction/{session}/stop", status_code=204)
    def stop_kitchen_interaction(session: str):
        live_kitchen.stop(session)

    @app.post("/api/kitchen/checks", status_code=202)
    def launch_kitchen_check(value: dict):
        try:
            if set(value) != {"seed"}:
                raise ValueError("Choose a scene seed.")
            return jobs.submit_kitchen(value["seed"])
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @app.get("/api/kitchen/previews/{name}")
    def kitchen_preview(name: str):
        from .kitchen_web import kitchen_manifest, preview_file, showcase

        manifest = kitchen_manifest(jobs.checkout)
        try:
            return FileResponse(
                preview_file(showcase(jobs.checkout, manifest), manifest, name),
                media_type="image/png",
            )
        except KeyError as error:
            raise HTTPException(404, "Kitchen camera view not found") from error

    @app.get("/api/kitchen/checks/{identity}/views/{name}")
    def kitchen_check_view(identity: str, name: str):
        from .kitchen_web import preview_file

        try:
            job = jobs.get(identity)
            rendering = job.get("summary", {}).get("rendering", {}).get("status", "complete")
            if job.get("kind") != "kitchen" or rendering != "complete":
                raise KeyError(identity)
            folder = jobs.runs / identity
            manifest = json.loads((folder / "config.json").read_text())
            return FileResponse(
                preview_file(folder / "data", manifest, name), media_type="image/png"
            )
        except (KeyError, OSError) as error:
            raise HTTPException(404, "Kitchen camera view not found") from error

    @app.post("/api/runs", status_code=202)
    def generate(value: dict):
        try:
            return jobs.submit(value)
        except (ValueError, TypeError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/preview", status_code=202)
    def preview(value: dict):
        try:
            return jobs.submit(value, preview=True)
        except (ValueError, TypeError) as error:
            raise HTTPException(400, str(error)) from error

    @app.get("/api/runs/{identity}/scene")
    def scene(identity: str):
        from fastapi.responses import JSONResponse

        try:
            value = jobs.scene(identity)
        except KeyError as error:
            raise HTTPException(404, "Run not found") from error
        except (OSError, ValueError) as error:
            raise HTTPException(503, "Live camera update is temporarily unavailable") from error
        return JSONResponse({"scene": value}, headers={"Cache-Control": "no-store"})

    @app.get("/api/runs/{identity}")
    def run(identity: str):
        try:
            return jobs.get(identity)
        except KeyError as error:
            raise HTTPException(404, "Run not found") from error

    @app.post("/api/runs/{identity}/stop")
    def stop(identity: str):
        try:
            return jobs.cancel(identity)
        except KeyError as error:
            raise HTTPException(404, "Run not found") from error

    @app.post("/api/runs/{identity}/export")
    def export_dataset(identity: str):
        try:
            return jobs.export_dataset(identity)
        except KeyError as error:
            raise HTTPException(404, "Run not found") from error
        except (ValueError, OSError) as error:
            raise HTTPException(400, str(error)) from error

    @app.get("/api/runs/{identity}/files/{name}")
    def artifact(identity: str, name: str):
        try:
            path = jobs.file(identity, name)
        except KeyError as error:
            raise HTTPException(404, "Artifact not found") from error
        return FileResponse(path, media_type="text/html" if name == "report.html" else None)

    return app


def running_app(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/api/app")
        response = connection.getresponse()
        raw = response.read(100000)
        value = json.loads(raw) if response.status == 200 else {}
        return value if value.get("product") == "roboscenario" else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def running_workspace(port):
    return (running_app(port) or {}).get("workspace")


def app_url(port):
    return f"http://127.0.0.1:{port}/"


def serve(*, port, workspace, checkout=None, no_browser=False, server_instance=None):
    import uvicorn
    from robogogogo.workbench.workflows.__main__ import open_browser_url

    workspace = Path(workspace).expanduser().resolve()
    url = app_url(port)
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", port))
    except OSError:
        listener.close()
        existing = running_app(port) or {}
        if existing.get("workspace") == str(workspace):
            if existing.get("api_revision") != API_REVISION:
                print(
                    "RoboScenario was updated. Stop the existing server with Ctrl+C, then run this command again to load the new app. Your runs and recordings are preserved.",
                    file=sys.stderr,
                )
                return 2
            print(f"RoboScenario is already running.\n{url}\nWorkspace: {workspace}", flush=True)
            if not no_browser:
                open_browser_url(url)
            return 0
        print(f"Port {port} is in use by another app/workspace; choose --port.", file=sys.stderr)
        return 2
    try:
        app = create_app(workspace, checkout=checkout, server_instance=server_instance)
        print(f"RoboScenario\n{url}\nWorkspace: {workspace}", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        if not no_browser:

            def browser():
                import time

                for _ in range(100):
                    if server.started:
                        open_browser_url(url)
                        return
                    if server.should_exit:
                        return
                    time.sleep(0.1)

            threading.Thread(target=browser, daemon=True).start()
        server.run(sockets=[listener])
        return 0
    except KeyboardInterrupt:
        return 0
    except (ValueError, OSError) as error:
        print(f"RoboScenario: {error}", file=sys.stderr)
        return 2
    finally:
        listener.close()
