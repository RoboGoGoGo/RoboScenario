"""The CLI, workspace and physical task catalog share the same object choices."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import HOME, task_catalog, tasks
from roboscenario.__main__ import main
from roboscenario.kitchen.station import TASKS, Station, default_ingredients
from roboscenario.scene_trials import manipulation, manipulation_catalog


def test_task_choices_match_workspace():
    (home,) = manipulation_catalog()
    assert home["actions"] == task_catalog.catalog()["actions"]
    assert {a["action"]: len(a["targets"]) for a in home["actions"]} == {"lift": 6, "place": 4}
    starts = {}
    for action in home["actions"]:
        for target in action["targets"]:
            spec = tasks.resolve(action["action"], target["key"])
            assert spec["room"] == HOME
            assert spec["task"] == target["command"]
            assert spec["ingredients"] == default_ingredients(spec["task"])
            station = Station(100, **spec)
            assert station.item == target["asset"]
            setup = spec["ingredients"]
            assert starts.setdefault(setup, station.initial) == station.initial
            scene = manipulation(HOME, seed=100, ingredients=setup)
            row = next(t for t in scene["tasks"] if t["id"] == spec["task"])
            assert row["target"] == station.item
            assert row["instruction"] == TASKS[spec["task"]]


def test_reject_unbound_object_or_action(tmp_path):
    path = tmp_path / "bad"
    for action, obj in [("place", "mug"), ("lift", "bowl"), ("unknown", "lime")]:
        with pytest.raises(ValueError):
            tasks.run(action, obj, save=path)
    with pytest.raises(ValueError):
        tasks.run("lift", "egg", seed=True, save=path)
    assert not path.exists()


def test_preview_is_scored_and_keeps_last_pose():
    import roboassets as ra
    from roboassets.solids import body_frame

    result = tasks.run("lift", "mug", seed=100, preview=True)
    assert result["outcome"]["passed"]
    assert result["times"][0] == 0
    assert result["times"][-1] == pytest.approx(6.3)
    assert all(len(poses) == len(result["times"]) for poses in result["motion"].values())
    mug = result["motion"]["cortado_mug.body"]
    # Scoring uses the center of mass, while the viewer moves the asset root.
    offset = body_frame(ra.load("cortado_mug", fidelity="L1"))[0][:, 3]
    centers = np.asarray(mug).reshape(-1, 3, 4) @ offset
    np.testing.assert_allclose(
        centers[-1] - centers[0], result["outcome"]["final_delta_m"], atol=1e-8
    )
    json.dumps(result, allow_nan=False)


def test_failed_attempt_is_recorded_and_reported(tmp_path, capsys):
    path = tmp_path / "negative"
    assert main(["task", "lift", "lime", "--control", "stationary", "--save", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"]["failure"] == "no_grasped_lift"
    assert result["task"] == "lift_lime"
    assert result["outcome"] == json.loads((path / "manifest.json").read_text())["outcome"]
    assert (path / "trace.npz").exists()


def test_workspace_preview_only_accepts_action_object_and_seed(tmp_path, monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    from roboscenario import viewer

    # Exercise HTTP parsing without binding a port or loading the camera renderer.
    monkeypatch.setattr(
        viewer,
        "ThreadingHTTPServer",
        lambda address, handler: SimpleNamespace(server_port=address[1], handler=handler),
    )
    server = viewer.make_server(8766, tmp_path)
    calls = []

    def simulate(action, obj, **options):
        calls.append((action, obj, options))
        return {"result": "ok"}

    monkeypatch.setattr(tasks, "run", simulate)

    def send(data, origin="http://localhost:8766"):
        body = json.dumps(data).encode()
        request = (
            "POST /api/tasks/run HTTP/1.0\r\nHost: localhost:8766\r\n"
            f"Origin: {origin}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n"
        ).encode() + body
        output = bytearray()
        stream = SimpleNamespace(makefile=lambda *args: BytesIO(request), sendall=output.extend)
        server.handler(stream, ("127.0.0.1", 1), server)
        return int(output.split()[1])

    payload = {"action": "lift", "object": "lime", "seed": 101}
    assert send(payload, "https://example.org") == 403
    assert send(dict(payload, save="trial")) == 400
    assert send(payload) == 200
    assert calls == [("lift", "lime", {"seed": 101, "preview": True})]
