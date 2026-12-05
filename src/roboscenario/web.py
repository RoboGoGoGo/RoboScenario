"""Small local workspace: choose a recipe, generate data, inspect your results."""

import http.client
import json
import socket
import sys
import threading
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from .workspace import Workspace

API_REVISION = "roboscenario-platform-v1"


def create_app(workspace, *, checkout=None):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse, HTMLResponse
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    if not files("robogogogo").joinpath("design/base.css").is_file():
        raise ValueError(
            "RoboGoGoGo's shared UI assets are missing. Relaunch ./roboscenario "
            "from the updated checkout to refresh its managed dependencies."
        )
    jobs = Workspace(workspace, checkout=checkout)

    @asynccontextmanager
    async def lifespan(app):
        yield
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
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home():
        return files("roboscenario").joinpath("web.html").read_text()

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

        if name not in ("composer.js", "composer.css", "component-editor.js"):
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
        return {
            "product": "roboscenario",
            "workspace": str(Path(workspace).resolve()),
            "api_revision": API_REVISION,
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
        return {"runs": jobs.list()}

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


def serve(*, port, workspace, checkout=None, no_browser=False):
    import uvicorn
    from robogogogo.workbench.workflows.__main__ import open_browser_url

    workspace = Path(workspace).expanduser().resolve()
    url = f"http://127.0.0.1:{port}/"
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
                    "RoboScenario was updated. Stop the existing server with Ctrl+C, then run this command again to load task authoring. Your runs and recordings are preserved.",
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
        app = create_app(workspace, checkout=checkout)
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
