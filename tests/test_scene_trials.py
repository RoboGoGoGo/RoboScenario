import io
import json
from zipfile import ZipFile

import numpy as np
import pytest

pytest.importorskip("roboassets.robots.inspection")
from roboscenario import scene_trials, tasks, workspace_runs
from roboscenario.sensor_capture import audit
from roboscenario.sensor_review import SensorReview
from roboscenario.workspace import diagnostic_catalog


def test_all_scenes_have_action_and_camera():
    for row in diagnostic_catalog():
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
            # Give each instance eight visible pixels even after the policy
            # camera crops its overscan. Repeat the IDs across the viewport.
            y, x = np.indices(self.shape, dtype=np.uint32)
            self.labels = ((y % 128) * min(w, 128) + x % 128) // 8

        def render_worlds(self, worlds, camera, *, transforms):
            return self.render_batch(worlds, (camera,))

        def render_batch(self, scene, cameras):
            shape = (len(cameras), *self.shape)
            return rg.Frame(
                np.zeros((*shape, 3), np.uint8),
                np.ones(shape, np.float32),
                np.broadcast_to(self.labels, shape),
                np.zeros((*shape, 3), np.float32),
            )

    class FakeDemo:
        def __init__(self, size, samples):
            self.shape = (*reversed(size), 3)

        def render(self, world, pose, camera):
            return np.zeros(self.shape, np.uint8)

    monkeypatch.setattr(rg.profiles, "DemoRenderer", FakeDemo)
    monkeypatch.setattr(rg, "Renderer", Fake)


def test_workspace_record_reopen_export_and_verify(tmp_path, renderer):
    uid = workspace_runs.run(
        tmp_path, "espresso_bar", "half_glass_door.leaf", "push", {"room": True, "rate": 10}
    )
    (summary,) = workspace_runs.history(tmp_path)
    assert summary["id"] == uid and not summary["vla"]
    review = SensorReview(tmp_path)
    data = workspace_runs.read(tmp_path, uid, review)
    assert data["frames"][-1] == 500 and len(data["motion"]["operator.sweep"]) == 501
    assert data["outcome"]["contact_ticks"] > 0
    frame = review.frame(data["sensors"]["id"], 0, 4)
    assert frame["cameras"]["arm"]["instance"] and "force_force_n" in frame["signals"]
    # Even a pre-migration recording marked VLA must stay out of new exports.
    old = tmp_path / "episodes" / uid / "summary.json"
    old.write_text(json.dumps(dict(summary, vla=True)))
    assert not workspace_runs.history(tmp_path)[0]["vla"]
    with pytest.raises(ValueError, match="manipulation"):
        workspace_runs.export(tmp_path, uid, "vla")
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


def test_export_recovers_step_targets_from_original_capture(tmp_path):
    from roboscenario.room_rgbd_capture import sha256

    uid = "b" * 32
    root = tmp_path / "episodes" / uid
    (root / "observations/000").mkdir(parents=True)
    (root / "source").mkdir()
    source = root / "source/manifest.json"
    source.write_text("{}")
    frames = []
    for tick in (0, 25):
        name = f"000/{tick:06}.npz"
        path = root / "observations" / name
        np.savez(path, previous_action=np.zeros((tick, 12)), wrist_rgb=np.zeros((2, 2, 3)))
        frames.append(dict(tick=tick, file=name, observation_sha256=sha256(path)))
    outcome = dict(
        passed=True, step_ticks=[8, 16, 24], step_targets=["sink.cold", "cup", "sink.cold"]
    )
    trial = dict(
        action="joint_effort",
        instruction="Fill the cup",
        robot="mobile_panda",
        control_hz=250,
        start_group="kitchen",
        frames=frames,
        outcome=outcome,
    )
    capture = root / "manifest.json"
    capture.write_text(json.dumps(dict(source_sha256=sha256(source), trials=[trial])))
    summary = dict(
        id=uid,
        scene="one_wall",
        task="fill_cup",
        control="teacher",
        passed=True,
        channels=["wrist_rgb"],
        step_ticks=outcome["step_ticks"],
        capture_sha256=sha256(capture),
    )
    original = json.dumps(summary)
    (root / "summary.json").write_text(original)
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as archive:
        meta = json.loads(archive.read("manifest.json"))
        assert meta["step_targets"] == outcome["step_targets"]
        assert meta["step_ticks"] == outcome["step_ticks"]
    assert (root / "summary.json").read_text() == original
    assert sha256(capture) == summary["capture_sha256"]
    with pytest.raises(ValueError, match="step target"):
        workspace_runs.step_metadata(dict(outcome, step_targets=["cup"]))


def test_diagnostic_has_no_vla(tmp_path, renderer):
    uid = workspace_runs.run(tmp_path, "espresso_bar", "half_glass_door.leaf", 10, {})
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert not data["vla"] and not data["robot"] and data["method"] == "direct_joint_effort"
    with pytest.raises(ValueError):
        workspace_runs.export(tmp_path, uid, "vla")


def test_workspace_http_replay_saved_pickup(tmp_path, renderer, monkeypatch):
    from threading import Thread
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from roboscenario.kitchen import review
    from roboscenario.viewer import make_server

    def request(path, body=None):
        req = Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Origin": base},
        )
        with urlopen(req, timeout=300) as response:
            if path.endswith(".zip"):
                return ZipFile(io.BytesIO(response.read()))
            return json.load(response)

    with make_server(0, tmp_path) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with pytest.raises(HTTPError) as error:
                request("/api/diagnostics/robot_cafe")
            assert error.value.code == 404
            assert request("/api/trials") == []
            with pytest.raises(HTTPError) as error:
                request("/api/tasks/record", dict(seed=102, demo=False))
            assert error.value.code == 405
            uid = tasks.record(tmp_path / "pickups", 102, demo=False)
            path = "/api/trials/" + uid
            data = request(path)
            assert data["seed"] == 102 and data["object"] == "mug"
            fridge = next(
                item for item in data["instances"] if item["model"].startswith("refrigerator")
            )
            assert fridge["model"] == "refrigerator_french_door"
            assert {"door", "door_right"} <= fridge["links"].keys()
            (row,) = request("/api/trials")
            assert row["id"] == uid and not row["has_demo"] and not row["has_preview"]
            monkeypatch.setattr(review, "SIZE", (160, 90))
            assert workspace_runs.ensure_kitchen_demo(tmp_path / "pickups", uid)
            assert not workspace_runs.ensure_kitchen_demo(tmp_path / "pickups", uid)
            (restored,) = request("/api/trials")
            assert restored == dict(row, has_demo=True, has_preview=True)
            assert request(path)["videos"] == list(review.VIEWS)
            assert request(path)["sensors"]["trials"][0]["demos"][0]["views"] == list(review.VIEWS)
            assert row["action_mode"] == data["action_mode"] == "arm_only"
            assert request(path)["commands"] == data["commands"]
            with request(path + "/vla.zip") as archive:
                assert archive.testzip() is None
                assert "active_actions.npy" in archive.namelist()
            with request(path + "/capture.zip") as archive:
                assert archive.testzip() is None and "source/manifest.json" in archive.namelist()

            track = tmp_path / "pickups" / "episodes" / uid / "demo/kitchen"
            for name in ("video/wrist.mp4", "preview.webp"):
                media = track / name
                original = media.read_bytes()
                damaged = b"truncated"
                media.write_bytes(damaged)
                with pytest.raises(ValueError, match=uid):
                    workspace_runs.ensure_kitchen_demo(tmp_path / "pickups", uid)
                assert media.read_bytes() == damaged
                media.write_bytes(original)
        finally:
            server.shutdown()
            thread.join()


def test_link_tracking_separates_robot_commands_and_fixture_motion(tmp_path, renderer):
    scene, task = "robot_cafe", "espresso_machine.shaft"
    uid = workspace_runs.run(tmp_path, scene, task, "follow", {"mount": "above", "rate": 20})
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert not data["vla"] and data["robot"] == "inspection_head"
    assert data["outcome"]["passed"] and not data["outcome"]["fixture"]["passed"]
    assert data["action"] == "joint_position" and data["joints"] == ["pan", "tilt"]
    assert len(data["motion"][task]) == len(data["motion"]["inspector.tilt"]) == 16
    assert np.asarray(data["commands"]).shape == (15, 2)
    assert list(data["visibility"][0]["inspection"]) == [task]
    path = tmp_path / "episodes" / uid
    assert audit(path / "source", path)["verified"]


def test_kitchen_manipulation(tmp_path, renderer, monkeypatch):
    from PIL import Image

    from roboscenario.kitchen import review

    monkeypatch.setattr(review, "SIZE", (160, 90))
    stack = {"roboassets": {"commit": "d" * 40}}
    monkeypatch.setattr(workspace_runs, "pickup_runtime", lambda: stack)
    pairs = 63
    uid = tasks.record(tmp_path, 102)
    manifest = json.loads((tmp_path / "episodes" / uid / "manifest.json").read_bytes())
    assert manifest["config"]["overscan_px"] == 64
    assert manifest["config"]["min_depth_m"] == 0.01
    assert manifest["config"]["max_depth_m"] == 10.0
    with Image.open(io.BytesIO(workspace_runs.thumbnail(tmp_path, uid))) as thumbnail:
        assert thumbnail.format == "JPEG" and thumbnail.size == (768, 432)
    with Image.open(io.BytesIO(workspace_runs.preview(tmp_path, uid))) as clip:
        assert clip.format == "WEBP" and clip.size == (640, 360)
    sensors = SensorReview(tmp_path)
    data = workspace_runs.read(tmp_path, uid, sensors)
    assert data["passed"] and data["vla"] and data["robot"] == "mobile_panda"
    trial = data["sensors"]["trials"][0]
    assert trial["sensors"] == ["onboard", "wrist"]
    (demo,) = trial["demos"]
    assert demo["views"] == ["room", "onboard", "front", "wrist"]
    assert demo["inspection"] == ["room", "front"]
    assert data["videos"] == demo["views"]
    for view in data["videos"]:
        assert workspace_runs.video(tmp_path, uid, view)[4:8] == b"ftyp"
    with pytest.raises(ValueError):
        workspace_runs.video(tmp_path, uid, "../onboard")
    assert demo["times"] == trial["times"]
    assert demo["matched"] == list(range(pairs + 1))
    for i in range(4):
        path = f"/api/sensors/{demo['id']}/0/{pairs}/{i}"
        with Image.open(io.BytesIO(sensors.request(path + ".jpg"))) as view:
            assert view.format == "JPEG" and view.size == review.SIZE
        with pytest.raises(ValueError):
            sensors.request(path + ".png")
    assert data["seed"] == 102 and data["outcome"]["peak_rise_m"] >= 0.08
    assert len(data["motion"]["cortado_mug.body"]) == pairs * 25 + 1
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as dataset:
        meta = json.loads(dataset.read("manifest.json"))
        assert meta["runtime"] == data["runtime"] == stack
        assert meta["cameras"] == ["onboard", "wrist"]
        assert meta["object"] == "mug" and meta["design"] == tasks.shuffle(102)["design"]
        assert len(meta["pairs"]) == pairs and meta["control_hz"] == 250
        actions = []
        for pair in meta["pairs"]:
            with np.load(io.BytesIO(dataset.read(pair["observation"]))) as obs:
                assert set(obs.files) == {
                    "onboard_rgb",
                    "onboard_depth_m",
                    "wrist_rgb",
                    "wrist_depth_m",
                    "q",
                    "v",
                }
                assert obs["wrist_rgb"].shape == (160, 224, 3)
            actions.extend(np.load(io.BytesIO(dataset.read(pair["action"]))))
        np.testing.assert_array_equal(actions, data["commands"])
        assert meta["action_mode"] == data["action_mode"] == "arm_only"
        assert meta["base_travel_m"] == data["base_travel_m"] == 0
        assert meta["action_groups"]["base"] == ["left_wheel", "right_wheel"]
        assert meta["active_joints"] == meta["joints"][2:]
        assert meta["active_indices"] == list(range(2, 12))
        active = np.load(io.BytesIO(dataset.read(meta["active_actions"])), allow_pickle=False)
        np.testing.assert_array_equal(active, np.array(actions)[:, 2:])
    root = tmp_path / "episodes" / uid
    assert audit(root / "source", root)["verified"]
    # The same export contract is available on archived parked recordings.
    old = json.loads((root / "summary.json").read_bytes())
    del old["action_mode"], old["base_travel_m"]
    (root / "summary.json").write_text(json.dumps(old))
    assert workspace_runs.summary(tmp_path, uid)["action_mode"] == "arm_only"


def test_lid_placement_exports_synchronized_wheel_and_arm_commands(tmp_path, renderer, monkeypatch):
    monkeypatch.setattr(workspace_runs, "pickup_runtime", lambda: {})
    uid = tasks.record(tmp_path, 1907, demo=False, action="place_lid")
    row = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert row["vla"] and row["covered"]
    assert row["action_mode"] == "arm_and_base"
    assert row["placement_side"] == "right" and row["destination"] == "heat_trivet"
    assert row["base_travel_m"] == pytest.approx(0.182, abs=0.001)
    assert len(row["motion"]["mobile_panda.base"]) == row["steps"] + 1
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as archive:
        meta = json.loads(archive.read("manifest.json"))
        for field in ("action_mode", "placement_side", "base_travel_m", "destination_position_m"):
            assert meta[field] == row[field]
        assert meta["active_joints"] == meta["joints"]
        assert meta["active_indices"] == list(range(12))
        active = np.load(io.BytesIO(archive.read(meta["active_actions"])), allow_pickle=False)
        np.testing.assert_array_equal(active, row["commands"])
        for pair in meta["pairs"]:
            interval = np.load(io.BytesIO(archive.read(pair["action"])), allow_pickle=False)
            np.testing.assert_array_equal(interval, active[pair["tick"] : pair["end_tick"]])


def test_kitchen_rejects_invalid_capture(tmp_path):
    for options in ({"seed": -1}, {"seed": True}, {"seed": None}, {"rate": 20}, {"sensors": []}):
        with pytest.raises(ValueError):
            workspace_runs.run(tmp_path, "home_kitchen", "lift", "teacher", options)


def test_only_successful_manipulation_is_eligible():
    summary = dict(
        scene="home_kitchen",
        task="lift",
        control="teacher",
        passed=True,
        channels=["wrist_rgb"],
    )
    assert workspace_runs._eligible(summary)
    for change in (
        dict(scene="scara_relays", task="left-right", control="reference"),
        dict(task="hold"),
        dict(control="weak"),
        dict(passed=False),
        dict(covered=False),
        dict(channels=["q"]),
    ):
        assert not workspace_runs._eligible(summary | change)


@pytest.mark.parametrize("action,seed", [("open", 843), ("close", 813)])
def test_drawer_record_replays_slide_and_exports_robot_actions(
    tmp_path, renderer, monkeypatch, action, seed
):
    monkeypatch.setattr(workspace_runs, "pickup_runtime", lambda: {})
    uid = tasks.record(tmp_path, seed, demo=False, action=action)
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert data["vla"] and data["object"] == "middle_drawer"
    link = data["item"]
    assert link == data["station"] + ".drawer_1"
    slide = np.array(data["motion"][link])[:, 3::4]
    assert len(slide) == 1126
    assert np.linalg.norm(slide[-1] - slide[0]) == pytest.approx(
        abs(data["outcome"]["drawer_travel_m"] - data.get("initial_opening_m", 0))
    )
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as archive:
        meta = json.loads(archive.read("manifest.json"))
        if action == "close":
            assert meta["initial_opening_m"] == data["initial_opening_m"] > 0.12
        assert meta["handle_position_m"] == data["handle_position_m"]
        assert len(meta["pairs"]) == 45
        assert meta["cameras"] == ["onboard", "wrist"]
        controls = np.concatenate(
            [np.load(io.BytesIO(archive.read(p["action"]))) for p in meta["pairs"]]
        )
        np.testing.assert_array_equal(controls, data["commands"])
        assert link not in meta["joints"]


def test_cabinet_export_uses_angles_and_arm_commands(tmp_path, renderer, monkeypatch):
    monkeypatch.setattr(workspace_runs, "pickup_runtime", lambda: {})
    uid = tasks.record(tmp_path, 1131, demo=False, action="close_cabinet")
    data = workspace_runs.read(tmp_path, uid, SensorReview(tmp_path))
    assert data["vla"] and data["object"] == "left_hinged_cabinet"
    link = data["station"] + ".door"
    assert data["item"] == link
    first, last = np.array(data["motion"][link])[[0, -1]].reshape(2, 3, 4)
    angle = np.arccos(first[:, 0] @ last[:, 0])
    assert angle == pytest.approx(data["initial_angle_rad"] - data["outcome"]["door_angle_rad"])
    with ZipFile(io.BytesIO(workspace_runs.export(tmp_path, uid, "vla"))) as archive:
        meta = json.loads(archive.read("manifest.json"))
        assert meta["initial_angle_rad"] == data["initial_angle_rad"]
        assert "initial_opening_m" not in meta
        assert len(meta["pairs"]) == 45
        assert link not in meta["joints"]
