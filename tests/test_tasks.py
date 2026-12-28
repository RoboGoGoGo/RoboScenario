"""The CLI, workspace and physical task catalog share the same object choices."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.__main__ import main
from roboscenario.shuffle import COUNTERS, FRONTS, KITCHENS


def test_shuffle_covers_each_set_and_never_repeats_adjacent_choices():
    rows = [tasks.shuffle(i) for i in range(120)]
    assert rows == [tasks.shuffle(i) for i in range(120)]
    for a, b in zip([tasks.shuffle(2**32 - 1), *rows[:-1]], rows, strict=True):
        assert a["scene"] != b["scene"]
        assert a["object"] != b["object"]
        assert all(a["design"][key] != b["design"][key] for key in a["design"])
    for i in range(0, 120, 6):
        assert {r["object"] for r in rows[i : i + 6]} == {t.key for t in tasks.TARGETS}
        assert {r["scene"] for r in rows[i : i + 3]} == set(KITCHENS)


def test_round_setup():
    for seed in range(102, 108):
        recipe = tasks.shuffle(seed)
        scene = tasks.round_setup(seed)
        assert recipe.items() <= scene.items()
        names = {item["name"] for item in scene["instances"]}
        assert scene["target"] in scene["payload"] and scene["subject"] in names
        assert set(scene["payload"]) <= names
        assert scene["start_motion"]
        finishes = {
            tuple(part["rgb"])
            for item in scene["instances"]
            if item["model"] == "cabinet"
            for parts in item["links"].values()
            for part in parts
        }
        assert FRONTS[recipe["design"]["fronts"]][0] in finishes
        assert COUNTERS[recipe["design"]["counter"]][0] in finishes


def test_reject_unbound_object_or_action():
    for action, obj in [("place", "mug"), ("lift", "bowl"), ("unknown", "lime")]:
        with pytest.raises(ValueError):
            tasks.run(action, obj)
    for seed in (True, -1, 2**32, 2.5):
        with pytest.raises(ValueError):
            tasks.shuffle(seed)


def test_preview_is_scored_and_keeps_last_pose():
    import roboassets as ra
    from roboassets.solids import body_frame

    result = tasks.run("lift", "mug", seed=102, preview=True)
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


def test_failed_attempt_is_reported(capsys):
    assert main(["task", "lift", "lime", "--control", "stationary"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"]["failure"] == "no_grasped_lift"
    assert result["object"] == "lime"


def test_workspace_preview_only_accepts_seed(tmp_path, monkeypatch):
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

    payload = {"seed": 101}
    assert send(payload, "https://example.org") == 403
    assert send(dict(payload, save="trial")) == 400
    assert send(payload) == 200
    assert calls == [("lift", tasks.shuffle(101)["object"], {"seed": 101, "preview": True})]


def test_collect_visits_consecutive_rounds_and_exports_only_eligible(tmp_path, monkeypatch):
    from roboscenario import workspace_runs

    seen = []

    def record(root, seed, demo):
        assert root == tmp_path / "pickups"
        assert demo
        seen.append(seed)
        return str(seed)

    monkeypatch.setattr(tasks, "record", record)
    monkeypatch.setattr(workspace_runs, "summary", lambda root, uid: dict(vla=uid != "103"))
    monkeypatch.setattr(workspace_runs, "export", lambda root, uid, kind: kind.encode())
    pairs = tmp_path / "pairs"
    assert (
        main(
            [
                "collect",
                "--rounds",
                "3",
                "--seed",
                "102",
                "--demo",
                "--workspace",
                str(tmp_path),
                "--output",
                str(pairs),
            ]
        )
        == 0
    )
    assert seen == [102, 103, 104]
    assert sorted(p.name for p in pairs.iterdir()) == ["102.zip", "104.zip"]


def test_lift_requires_continuous_bilateral_grasp_without_support(monkeypatch):
    from types import SimpleNamespace

    from roboscenario.kitchen import outcomes

    monkeypatch.setattr(outcomes, "_clear", lambda station, data: True)
    station = SimpleNamespace(items=["mug", "cup"], item="mug")
    n = tasks.HOLD_TICKS + 2
    data = dict(
        position=np.zeros((n, 2, 3)),
        jaw_n=np.zeros((n, 2, 2)),
        support_n=np.zeros((n, 2)),
        contact_n=np.zeros(n),
    )
    data["position"][1:, 0, 2] = tasks.LIFT_M
    data["jaw_n"][:, 0, :] = 1
    assert outcomes.score(station, data)["passed"]
    data["support_n"][-1, 0] = 1
    assert outcomes.score(station, data)["failure"] == "lost_grasp"
    data["support_n"][-1, 0] = 0
    data["jaw_n"][:, 0, 1] = 0
    assert outcomes.score(station, data)["failure"] == "no_grasped_lift"
