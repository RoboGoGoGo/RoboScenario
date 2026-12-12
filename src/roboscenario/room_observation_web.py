"""Read-only local access to a verified three-room observation campaign."""

import hashlib
import json
from pathlib import Path


def current_campaign(checkout):
    if checkout is None:
        raise ValueError("Room observations are not prepared in this installation")
    runs = (Path(checkout) / "runs").resolve()
    pointer = json.loads((runs / "room-observations-current.json").read_text())
    if pointer.get("schema") != "roboscenario-room-observation-release-v1":
        raise ValueError("Unsupported room observation release")
    folder = (runs / pointer["campaign"]).resolve()
    if not folder.is_relative_to(runs):
        raise ValueError("Room observations must remain in the local runs directory")
    manifest = folder / "campaign.json"
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != pointer["campaign_sha256"]:
        raise ValueError("The room observation campaign changed")
    campaign = json.loads(manifest.read_text())
    if (
        not campaign.get("completed")
        or not campaign.get("passed")
        or {row["room"] for row in campaign["rooms"] if row["passed"]}
        != {"living-room", "bedroom", "laundry"}
    ):
        raise ValueError("All three room observations must be complete")
    return folder


def install_room_observation_routes(app, jobs):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    def resource(name):
        try:
            root = current_campaign(jobs.checkout)
            path = (root / name).resolve()
            if (
                not path.is_relative_to(root)
                or not path.is_file()
                or path.suffix
                not in (
                    ".html",
                    ".png",
                    ".json",
                    ".npz",
                )
            ):
                raise ValueError("Unknown room observation file")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(404, "Room observations are not available") from error
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @app.get("/room-observations", include_in_schema=False)
    def observations_redirect():
        from fastapi.responses import RedirectResponse

        return RedirectResponse("/room-observations/", status_code=307)

    @app.get("/room-observations/", include_in_schema=False)
    def observations_home():
        return resource("index.html")

    @app.get("/room-observations/{name:path}", include_in_schema=False)
    def observations_file(name: str):
        return resource(name)
