import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from roboscenario.room_reconstruction_web import install_room_reconstruction_routes
from roboscenario.room_rgbd_capture import sha256


def test_reconstruction_routes_require_complete_release_and_reject_escape(tmp_path):
    fastapi = pytest.importorskip("fastapi")
    app = fastapi.FastAPI()
    install_room_reconstruction_routes(app, SimpleNamespace(checkout=tmp_path))
    endpoints = {route.path: route.endpoint for route in app.routes}
    home = endpoints["/room-reconstructions/"]
    resource = endpoints["/room-reconstructions/{name:path}"]
    with pytest.raises(fastapi.HTTPException):
        home()
    root = tmp_path / "runs/reconstructed"
    root.mkdir(parents=True)
    (root / "index.html").write_text("<h1>Reconstructed rooms</h1>")
    outside = tmp_path / "outside.json"
    outside.write_text("private")
    (root / "escape.json").symlink_to(outside)
    (root / "private.log").write_text("not a room artifact")
    campaign = root / "campaign.json"
    value = dict(
        schema="roboscenario-reconstruction-campaign-v1",
        completed=True,
        passed=True,
        rooms=[dict(room=room, passed=True) for room in ("living-room", "bedroom", "laundry")],
    )
    campaign.write_text(json.dumps(value))
    pointer = root.parent / "room-reconstructions-current.json"

    def point():
        pointer.write_text(
            json.dumps(
                dict(
                    schema="roboscenario-reconstruction-release-v1",
                    campaign="reconstructed",
                    campaign_sha256=sha256(campaign),
                )
            )
        )

    point()
    assert Path(home().path) == root / "index.html"
    for name in ("../outside.json", "escape.json", "private.log"):
        with pytest.raises(fastapi.HTTPException):
            resource(name)
    value["rooms"][-1]["passed"] = False
    campaign.write_text(json.dumps(value))
    point()
    with pytest.raises(fastapi.HTTPException):
        home()
