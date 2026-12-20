import io
import json
from zipfile import ZipFile

import numpy as np
import pytest

pytest.importorskip("roboassets.robots.inspection")
from roboscenario import scene_trials, workspace_runs
from roboscenario.sensor_capture import audit
from roboscenario.sensor_review import SensorReview
from roboscenario.workspace import catalog


def test_all_scenes_have_action_and_camera():
    for row in catalog():
        scene = scene_trials.describe(row["id"])
        t = scene["tasks"][-1]
        assert t["kind"] == "inspection"
        s, _, actions, score = scene_trials.execute(
            row["id"], t["id"], "track", "left", t["target"]
        )
        assert score["passed"] and score["angle_error_deg"] < 0.001
        assert "inspection" in t["sensors"]
        assert np.max(np.abs(s.v)) <= 2 and len(actions) == 50
        assert np.array_equal(s.q[1:], actions)


@pytest.mark.parametrize(
    "scene,task",
    [("espresso_bar", "half_glass_door.leaf"), ("studio_apartment", "panel_door.leaf")],
)
def test_roller_causes_opening(scene, task):
    for mode in ("push", "off"):
        s, _, a, score = scene_trials.execute(scene, task, mode)
        assert score["fixture_effort"] == 0 and score["passed"] is (mode == "push")
        if mode == "push":
            assert score["contact_ticks"] and s.loads.any() and np.any(a)
            assert s.travel[-1] >= score["task"]["goal"]
        else:
            assert not s.loads.any() and not a.any() and not any(s.travel)


@pytest.fixture
def renderer(monkeypatch):
    rg = pytest.importorskip("robographics")
    pytest.importorskip("robographics.profiles")

    class Fake:
        def __init__(self, w, h, **options):
            self.shape = h, w

        def render_batch(self, scene, cameras):
            shape = (len(cameras), *self.shape)
            return rg.Frame(
                np.zeros((*shape, 3), np.uint8),
                np.ones(shape, np.float32),
                np.ones(shape, np.uint32),
                np.zeros((*shape, 3), np.float32),
            )

    monkeypatch.setattr(rg, "Renderer", Fake)


def test_workspace_record_reopen_export_and_verify(tmp_path, renderer):
    uid = workspace_runs.run(
        tmp_path, "espresso_bar", "half_glass_door.leaf", "push", {"room": True, "rate": 10}
    )
    (summary,) = workspace_runs.history(tmp_path)
    assert summary["id"] == uid and summary["vla"]
    review = SensorReview(tmp_path)
    data = workspace_runs.read(tmp_path, uid, review)
    assert data["frames"][-1] == 500 and len(data["motion"]["operator.sweep"]) == 501
    assert data["outcome"]["contact_ticks"] > 0
    frame = review.frame(data["sensors"]["id"], 0, 4)
    assert frame["cameras"]["arm"]["instance"] and "force_force_n" in frame["signals"]
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as dataset:
        meta = json.loads(dataset.read("manifest.json"))
        actions = []
        for pair in meta["pairs"]:
            with np.load(io.BytesIO(dataset.read(pair["observation"]))) as obs:
                assert set(obs.files) == {
                    "arm_rgb",
                    "room_rgb",
                    "arm_depth_m",
                    "room_depth_m",
                    "force_force_n",
                    "q",
                    "v",
                }
            actions.extend(np.load(io.BytesIO(dataset.read(pair["action"]))))
        np.testing.assert_array_equal(actions, data["commands"])
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "capture"))) as dataset:
        target = tmp_path / "restore"
        dataset.extractall(target)
        assert audit(target / "source", target)["verified"]
    root = tmp_path / "episodes" / uid
    (root / "observations/000/000000.npz").write_bytes(b"changed")
    with pytest.raises(ValueError):
        workspace_runs.export(tmp_path, uid, "vla")
    with pytest.raises(ValueError):
        workspace_runs.read(tmp_path, "../escape", review)


def test_diagnostic_has_no_vla(tmp_path, renderer):
    uid = workspace_runs.run(tmp_path, "espresso_bar", "half_glass_door.leaf", 10, {})
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert not data["vla"] and not data["robot"] and data["method"] == "direct_joint_effort"
    with pytest.raises(ValueError):
        workspace_runs.export(tmp_path, uid, "vla")


def test_workspace_http_record_and_resume(tmp_path, renderer):
    from threading import Thread
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from roboscenario.viewer import make_server

    def request(path, body=None):
        req = Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Origin": base},
        )
        with urlopen(req, timeout=30) as response:
            if path.endswith(".zip"):
                return ZipFile(io.BytesIO(response.read()))
            return json.load(response)

    with make_server(0, tmp_path) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            scene = request("/api/scenes/robot_cafe")
            target = scene["tasks"][-1]["target"]
            config = dict(scene="robot_cafe", task="inspection", control="track")
            for record in ({"width": 1}, {"sensors": ["missing"], "target": target}):
                with pytest.raises(HTTPError) as error:
                    request("/api/trials", dict(config, record=record))
                assert error.value.code == 400
            assert request("/api/trials") == []
            data = request(
                "/api/trials",
                dict(config, record=dict(target=target, mount="right", rate=5)),
            )
            uid = data["id"]
            path = "/api/trials/" + uid
            assert request("/api/trials")[0]["id"] == uid
            assert request(path)["commands"] == data["commands"]
            assert data["mount"] == "right" and data["frames"] == list(range(0, 51, 10))
            with request(path + "/vla.zip") as archive:
                assert len(json.loads(archive.read("manifest.json"))["pairs"]) == 5
            with request(path + "/capture.zip") as archive:
                assert archive.testzip() is None and "source/manifest.json" in archive.namelist()
        finally:
            server.shutdown()
            thread.join()


def test_link_tracking_separates_robot_commands_and_fixture_motion(tmp_path, renderer):
    scene, task = "robot_cafe", "espresso_machine.shaft"
    uid = workspace_runs.run(tmp_path, scene, task, "follow", {"mount": "above", "rate": 20})
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert data["vla"] and data["robot"] == "inspection_head"
    assert data["outcome"]["passed"] and not data["outcome"]["fixture"]["passed"]
    assert data["action"] == "joint_position" and data["joints"] == ["pan", "tilt"]
    assert len(data["motion"][task]) == len(data["motion"]["inspector.tilt"]) == 16
    assert np.asarray(data["commands"]).shape == (15, 2)
    assert list(data["visibility"][0]["inspection"]) == [task]
    path = tmp_path / "episodes" / uid
    assert audit(path / "source", path)["verified"]
