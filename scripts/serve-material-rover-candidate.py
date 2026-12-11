#!/usr/bin/env python3
"""Private UI qualification server; does not alter published room selection."""

import argparse
import json
from pathlib import Path

import uvicorn
from starlette.responses import JSONResponse

from roboscenario import domestic_web
from roboscenario.web import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    original_install = domestic_web.install_domestic_routes

    def install(app, jobs, manual):
        if manual.kind == "bedroom":
            manual.robot_view.qualified = False
        original_install(app, jobs, manual)

    domestic_web.install_domestic_routes = install
    app = create_app(
        args.workspace,
        checkout=Path(__file__).resolve().parents[1],
        server_instance="private-bedroom-rover-v1",
    )

    @app.middleware("http")
    async def candidate_metadata(request, call_next):
        response = await call_next(request)
        if (
            request.method == "GET"
            and request.url.path == "/api/bedroom"
            and response.status_code == 200
        ):
            body = b"".join([chunk async for chunk in response.body_iterator])
            value = json.loads(body)
            value.update(
                robot_view_available=True,
                robot_view_cameras=dict(
                    front="rover_front", scene="overview", wrist="robot0_eye_in_hand"
                ),
                experimental_rover=True,
            )
            return JSONResponse(value)
        return response

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
