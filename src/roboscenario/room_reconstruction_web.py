"""Read-only access to a completed three-room reconstructed candidate release."""

import json
from pathlib import Path

from .room_rgbd_capture import sha256


def current_reconstruction(checkout):
    if checkout is None:
        raise ValueError("Room reconstructions are not prepared")
    runs = (Path(checkout) / "runs").resolve()
    pointer = json.loads((runs / "room-reconstructions-current.json").read_text())
    if pointer.get("schema") != "roboscenario-reconstruction-release-v1":
        raise ValueError("Unsupported reconstructed room release")
    root = (runs / pointer["campaign"]).resolve()
    if (
        not root.is_relative_to(runs)
        or sha256(root / "campaign.json") != pointer["campaign_sha256"]
    ):
        raise ValueError("The reconstructed room release changed")
    campaign = json.loads((root / "campaign.json").read_text())
    if (
        campaign.get("schema") != "roboscenario-reconstruction-campaign-v1"
        or not campaign.get("completed")
        or not campaign.get("passed")
        or len(campaign["rooms"]) != 3
        or {row["room"] for row in campaign["rooms"] if row["passed"]}
        != {"living-room", "bedroom", "laundry"}
    ):
        raise ValueError("All reconstructed room checks must pass")
    return root


def install_room_reconstruction_routes(app, jobs):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse, RedirectResponse

    def resource(name):
        try:
            root = current_reconstruction(jobs.checkout)
            path = (root / name).resolve()
            if (
                not path.is_relative_to(root)
                or not path.is_file()
                or path.suffix not in (".html", ".png", ".json", ".npz", ".xml", ".obj")
            ):
                raise ValueError("Unknown reconstructed room file")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(404, "Room reconstructions are not available") from error
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @app.get("/room-reconstructions", include_in_schema=False)
    def reconstructed_redirect():
        return RedirectResponse("/room-reconstructions/", status_code=307)

    @app.get("/room-reconstructions/", include_in_schema=False)
    def reconstructed_home():
        return resource("index.html")

    @app.get("/room-reconstructions/{name:path}", include_in_schema=False)
    def reconstructed_file(name: str):
        return resource(name)
