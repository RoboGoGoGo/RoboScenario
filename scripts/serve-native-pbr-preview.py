#!/usr/bin/env python3
"""Private native PBR renderer workcell, with no Workspace/job generation API."""

import argparse
import hashlib
import json
import os
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from roboscenario.pbr_room_runtime import PBRLaundry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8774)
    parser.add_argument("--optics-qualification", type=Path)
    parser.add_argument("--room",choices=("laundry","bedroom"),default="laundry")
    parser.add_argument("--pose-qualification",type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.room == "bedroom":
        if args.pose_qualification is None or args.optics_qualification is not None:
            parser.error("Use the bedroom pose qualification without a laundry optical correction")
        from roboscenario.pbr_bedroom_runtime import PBRBedroom

        runtime = PBRBedroom(args.artifact,pose_qualification=args.pose_qualification)
    else:
        runtime = PBRLaundry(args.artifact.resolve(), optics_qualification=args.optics_qualification)
    implementation = {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in (
        "scripts/serve-native-pbr-preview.py","src/roboscenario/pbr_room_runtime.py",
        "src/roboscenario/native_visual_surface.py","src/roboscenario/pbr-room.js",
        "src/roboscenario/pbr-room.html","src/roboscenario/pbr_bedroom_runtime.py",
        "src/roboscenario/native_pose.py","src/roboscenario/native_rod_visual.py",
    )}
    artifact_manifest_sha256 = hashlib.sha256((args.artifact / "manifest.json").read_bytes()).hexdigest()
    if args.room == "bedroom":
        profile = dict(room="bedroom",name="Willow & Linen",floor_geometry="floor",ceiling_geometry="interior_ceiling",scene_angles=dict(overview="Room overview",bed="Bed",bedside="Bedside",wardrobe="Wardrobe",dresser="Dresser",desk="Desk"))
    else:
        profile = dict(room="laundry",name="Linen & Clay",floor_geometry="room_floor",ceiling_geometry="laundry_ceiling",scene_angles=dict(overview="Room overview",transfer="Washer and basket",storage="Storage and sink",folding="Folding station",supplies="Supply shelf",cupboard="Wall cupboard"))
    lock = threading.Lock()
    instance = uuid.uuid4().hex

    @asynccontextmanager
    async def lifespan(app):
        yield
        runtime.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/vendor/three", StaticFiles(directory=root / "runs/room-renderer/node_modules/three"))
    app.mount("/scene", StaticFiles(directory=args.artifact.resolve()))

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse(dict(detail="Use the local preview controls"), status_code=403)
        return await call_next(request)

    @app.get("/")
    def home():
        return FileResponse(root / "src/roboscenario/pbr-room.html")

    @app.get("/pbr-room.js")
    def javascript():
        return FileResponse(root / "src/roboscenario/pbr-room.js", media_type="text/javascript")

    @app.get("/api/identity")
    def identity():
        return dict(schema="roboscenario-private-native-pbr-v1", native_model_sha256=runtime.view.identity, server_pid=os.getpid(), server_instance=instance, implementation_sha256=implementation,artifact_manifest_sha256=artifact_manifest_sha256,profile=profile,private=True, recording=False, generated_episodes=0)

    @app.post("/api/pose")
    def pose(value: dict):
        try:
            with lock:
                return runtime.command(value)
        except (ValueError, KeyError, TypeError) as error:
            raise HTTPException(400, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    print(json.dumps(identity()), flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
