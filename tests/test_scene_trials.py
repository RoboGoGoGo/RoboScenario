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
