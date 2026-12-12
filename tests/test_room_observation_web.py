"""Local observation files cannot serve arbitrary paths or incomplete campaigns."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from roboscenario.room_observation_web import install_room_observation_routes


def test_only_complete_local_campaign_is_served(tmp_path):
    fastapi = pytest.importorskip("fastapi")

    app = fastapi.FastAPI(
        telemetry={
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
            "auto_configure": False,
        }
    )
    install_room_observation_routes(app, SimpleNamespace(checkout=tmp_path))
    from pathlib import Path

    endpoints = {route.path: route.endpoint for route in app.routes}
    home = endpoints["/room-observations/"]
    resource = endpoints["/room-observations/{name:path}"]
    with pytest.raises(fastapi.HTTPException) as unavailable:
        home()
    assert unavailable.value.status_code == 404
    folder = tmp_path / "runs/observations"
    folder.mkdir(parents=True)
    (folder / "index.html").write_text("<h1>Three rooms</h1>")
    (folder / "secret.log").write_text("not an observation")
    campaign = folder / "campaign.json"
    campaign.write_text(
        json.dumps(
            dict(
                completed=True,
                passed=True,
                rooms=[
                    dict(room=room, passed=True) for room in ("living-room", "bedroom", "laundry")
                ],
            )
        )
    )
    pointer = folder.parent / "room-observations-current.json"
    pointer.write_text(
        json.dumps(
            dict(
                schema="roboscenario-room-observation-release-v1",
                campaign="observations",
                campaign_sha256=hashlib.sha256(campaign.read_bytes()).hexdigest(),
            )
        )
    )
    assert Path(home().path).read_text() == "<h1>Three rooms</h1>"
    for forbidden in ("secret.log", "../outside.json"):
        with pytest.raises(fastapi.HTTPException) as rejected:
            resource(forbidden)
        assert rejected.value.status_code == 404
    campaign.write_text('{"passed":false}')
    with pytest.raises(fastapi.HTTPException):
        home()
