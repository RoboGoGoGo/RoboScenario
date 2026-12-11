"""Robot trial integrity, failure preservation and native recording boundaries."""

import json
import os

import pytest

from roboscenario.household_robot import make_adapter, task_config
from roboscenario.workspace import ACTIVE, Workspace


def test_native_rotation_residual_matches_reference_at_zero_pi_and_random_poses():
    pytest.importorskip("mujoco")
    import numpy as np
    from scipy.spatial.transform import Rotation

    from roboscenario.household_ik import rotation_error

    actuals = Rotation.random(100, random_state=19).as_matrix()
    targets = Rotation.random(100, random_state=23).as_matrix()
    for actual, target in zip(actuals, targets):
        expected = Rotation.from_matrix(target @ actual.T).as_rotvec()
        np.testing.assert_allclose(rotation_error(target, actual), expected, atol=2e-14)
    for axis in np.eye(3):
        for angle in (0, 1e-14, np.pi - 1e-12, np.pi, np.pi + 1e-12, 2 * np.pi):
            target = Rotation.from_rotvec(axis * angle).as_matrix()
            expected = Rotation.from_matrix(target).as_rotvec()
            np.testing.assert_allclose(rotation_error(target, np.eye(3)), expected, atol=2e-14)


def test_texture_changes_invalidate_the_robot_task_before_native_construction(monkeypatch):
    from pathlib import Path

    from roboscenario import household_robot

    config = task_config()
    texture = Path(household_robot.__file__).with_name("textures") / "linen-weave.png"
    original = Path.read_bytes

    def changed(path):
        data = original(path)
        return data + b"changed" if path == texture else data

    monkeypatch.setattr(Path, "read_bytes", changed)
    with pytest.raises(ValueError, match="implementation changed"):
        make_adapter(config)


def test_stale_robot_task_is_rejected_before_native_construction():
    from dataclasses import replace

    config = task_config()
    with pytest.raises(ValueError, match="implementation changed"):
        make_adapter(replace(config, kwargs={**config.kwargs, "task_revision": "stale"}))


@pytest.mark.parametrize(
    "room,asset",
    [("living-room", "reading-lamp"), ("bedroom", "desk-lamp"), ("bedroom", "pillow-cream")],
)
def test_stationary_platform_does_not_intersect_authored_furniture(room, asset):
    mj = pytest.importorskip("mujoco")
    from xml.etree import ElementTree as ET

    import numpy as np

    from roboscenario.domestic_model import ROOMS, build
    from roboscenario.household_stances import choose_stance

    xml, _ = build(room)
    authored = mj.MjModel.from_xml_string(xml)
    spec = next(p for p in ROOMS[room]["props"] if p["id"] == asset)
    position, _ = choose_stance(authored, np.array(spec["pos"]), spec["station"])
    root = ET.fromstring(xml)
    body = ET.SubElement(
        root.find("worldbody"),
        "body",
        name="test_platform",
        pos=f"{position[0]} {position[1]} {position[2] / 2 + 0.005}",
    )
    ET.SubElement(body, "freejoint")
    ET.SubElement(
        body,
        "geom",
        name="platform_probe",
        type="box",
        size=f".12 .12 {position[2] / 2 - 0.005}",
        mass="1",
    )
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    probe = model.geom("platform_probe").id
    hits = [
        model.geom(c.geom2 if c.geom1 == probe else c.geom1).name
        for c in data.contact[: data.ncon]
        if probe in (c.geom1, c.geom2)
    ]
    assert not hits, hits


def test_qualification_records_unattempted_storage_instead_of_claiming_success(
    tmp_path, monkeypatch
):
    import sys

    from roboscenario.household_qualification import main

    output = tmp_path / "gated"
    monkeypatch.setattr(
        sys,
        "argv",
        ["qualify", "--rooms", "bedroom", "--assets", "wardrobe-linen", "--output", str(output)],
    )
    assert main() == 1
    receipt = json.loads((output / "summary.json").read_text())
    assert not receipt["passed"] and receipt["trials"] == 0
    assert receipt["blocked"][0]["asset"] == "wardrobe-linen"


@pytest.mark.parametrize("passed", [False, True])
def test_valid_robot_failure_is_completed_and_downloadable(tmp_path, monkeypatch, passed):
    from roboscenario.generate import write_json

    runner = tmp_path / "runner.sh"
    runner.touch()
    monkeypatch.setattr("roboscenario.kitchen_web.native_room_runner", lambda *_: runner)

    def command(self, identity, args, **kwargs):
        job = self.get(identity)
        folder = self.runs / identity / "data"
        folder.mkdir()
        write_json(
            folder / "summary.json",
            dict(
                schema="roboscenario-household-robot-campaign-v1",
                room=job["room"],
                asset=job["asset"],
                goal=job["goal"],
                task_revision=job["task_revision"],
                policy="scripted",
                trials=1,
                runs=[dict(seed=job["seed"])],
                passed=passed,
            ),
        )
        trial = folder / f"seed-{job['seed']}"
        trial.mkdir()
        (trial / "episode.rwepisode").write_bytes(b"retained")
        for phase, expected in (
            ("preparing", "Preparing the robot scene"),
            ("running", "Running native Panda"),
            ("saving", "Saving the robot recording"),
        ):
            write_json(
                trial / "progress.json",
                dict(
                    schema="roboscenario-household-robot-progress-v1",
                    task_revision=job["task_revision"],
                    phase=phase,
                    frame_ready=False,
                ),
            )
            assert self.get(identity)["message"].startswith(expected)
        return 0 if passed else 1

    monkeypatch.setattr(Workspace, "_command", command)
    manager = Workspace(tmp_path / "workspace", checkout=tmp_path)
    try:
        import time

        job = manager.submit_household_robot(
            "living-room", dict(seed=4101, asset="robot-toy", goal="lift")
        )
        for _ in range(100):
            result = manager.get(job["id"])
            if result["status"] not in ACTIVE:
                break
            time.sleep(0.02)
        assert result["status"] == "complete"
        assert result["summary"]["passed"] is passed
        assert result["message"].startswith("Robot trial")
        assert manager.file(job["id"], "episode.rwepisode").read_bytes() == b"retained"
        with pytest.raises(KeyError):
            manager.file(job["id"], "../../model.xml")
        with pytest.raises(ValueError, match="generation"):
            manager.export_dataset(job["id"])
        with pytest.raises(ValueError):
            manager.submit_household_robot(
                "living-room", dict(seed=True, asset="robot-toy", goal="lift")
            )
    finally:
        manager.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in native storage cameras"
)
@pytest.mark.parametrize(
    "room,asset,goal",
    [
        ("living-room", "media-door-left", "open"),
        ("living-room", "media-door-right", "open"),
        ("bedroom", "wardrobe-right", "close"),
        ("living-room", "media-door-left", "close"),
        ("living-room", "toy-chest", "open"),
        ("bedroom", "wardrobe-right", "open"),
    ],
)
def test_storage_camera_frames_the_handle_without_furniture_occlusion(room, asset, goal):
    import mujoco
    import numpy as np

    adapter = make_adapter(task_config(room, asset, goal))
    try:
        adapter.reset(203301)
        env = adapter.env
        model, data = env.sim.model._model, env.sim.data._data
        camera = model.camera("manipulation").id
        import copy

        view_model = copy.copy(model)
        for geom in range(view_model.ngeom):
            if (view_model.geom(geom).name or "").startswith(("robot0_", "gripper0_")):
                view_model.geom_group[geom] = 5
        mask = np.ones(6, dtype=np.uint8)
        mask[5] = 0
        view_data = mujoco.MjData(view_model)

        def assert_visible():
            # The robot may cover its handle while interacting. Check that
            # furniture does not hide the task, including behind that arm.
            view_data.qpos[:] = data.qpos
            mujoco.mj_forward(view_model, view_data)
            eye = view_data.cam_xpos[camera]
            delta = view_data.geom_xpos[env.handle_id] - eye
            length = np.linalg.norm(delta)
            hit = np.empty(1, dtype=np.int32)
            distance = mujoco.mj_ray(
                view_model, view_data, eye, delta / length, mask, True, -1, hit
            )
            assert distance < 0 or distance >= length - 0.075, view_model.geom(hit[0]).name
            relative = view_data.cam_xmat[camera].reshape(3, 3).T @ delta
            assert -relative[2] > 0
            assert max(abs(relative[:2])) < np.tan(np.deg2rad(22.5)) * -relative[2]

        assert_visible()
        from roboscenario.household_fixture_controller import HouseholdFixtureController

        controller = HouseholdFixtureController(env)
        for _ in range(adapter.spec.config.max_steps):
            result = adapter.step(controller.action())
            if result.terminated or result.truncated:
                break
        assert result.success
        assert_visible()
    finally:
        adapter.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1",
    reason="Opt-in native Panda/MuJoCo recording",
)
def test_native_contacts_record_success_failure_and_cancelled_transitions(tmp_path, monkeypatch):
    from pathlib import Path

    from robogogogo.workbench.episodes import Episode

    from roboscenario.generate import write_json
    from roboscenario.household_trials import run_trial

    progress_events = []

    def record_progress(path, value):
        if path.name == "progress.json":
            progress_events.append(value.copy())
        write_json(path, value)

    monkeypatch.setattr("roboscenario.household_trials.write_json", record_progress)
    for policy, cancelled in (("scripted", False), ("zero", False), ("zero", True)):
        path = tmp_path / (policy + str(cancelled))
        progress_events.clear()
        result = run_trial(task_config(), 200131, path, policy, lambda: cancelled)
        episode = Episode(path / "episode.rwepisode")
        assert progress_events[0]["phase"] == "preparing"
        assert progress_events[0]["steps"] == 0
        assert not progress_events[0]["frame_ready"]
        assert progress_events[-2]["phase"] == "saving"
        assert progress_events[-1]["phase"] == ("cancelled" if cancelled else "complete")
        assert progress_events[-1]["steps"] == result["steps"]
        assert all(seconds >= 0 for seconds in result["phase_seconds"].values())
        assert abs(sum(result["phase_seconds"].values()) - result["wall_seconds"]) < 0.01
        assert episode.steps == result["steps"]
        assert episode.data["state"].shape == (episode.steps + 1, 71)
        assert episode.data["action"].shape == (episode.steps, 7)
        assert result["passed"] is (policy == "scripted")
        assert result["end_reason"] == (
            "cancelled" if cancelled else "success" if policy == "scripted" else "horizon"
        )
        assert json.loads((path / "summary.json").read_text())["passed"] is result["passed"]
        assert all(not d["household"]["manual_assistance"] for d in episode.diagnostics)
        assert (path / "model.xml").is_file()
        assert len(list((path / "sources").glob("*.py"))) == 11
        assert (path / "sources/textures/linen-weave.png").read_bytes() == (
            Path(__file__).parents[1] / "src/roboscenario/textures/linen-weave.png"
        ).read_bytes()
        if policy == "scripted":
            assert result["grasp_passed"] and result["lift_passed"]
            assert result["peak_lift_m"] > 0.04


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in native receiver geometry"
)
def test_containment_is_invariant_when_receiver_and_contents_rotate_together():
    import mujoco
    import numpy as np
    from scipy.spatial.transform import Rotation

    adapter = make_adapter(task_config(asset="building-block", goal="basket"))
    try:
        adapter.reset(0)
        native, data = adapter.env.sim.model._model, adapter.env.sim.data._data
        basket = int(native.joint("woven-basket_free").qposadr[0])
        block = int(native.joint("building-block_free").qposadr[0])
        origin = np.array([0.3, 0.2, 0.05])
        point = origin + [0, 0, 0.055]
        for rotation in (Rotation.identity(), Rotation.from_euler("zx", [0.9, 0.4])):
            quat = rotation.as_quat(scalar_first=True)
            data.qpos[basket : basket + 7] = np.r_[rotation.apply(origin), quat]
            data.qpos[block : block + 7] = np.r_[rotation.apply(point), quat]
            mujoco.mj_forward(native, data)
            assert adapter.env.evidence()["inside"]
            data.qpos[block : block + 3] += rotation.apply([0.5, 0, 0])
            mujoco.mj_forward(native, data)
            assert not adapter.env.evidence()["inside"]
    finally:
        adapter.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1",
    reason="Opt-in native numerical-failure handling",
)
def test_native_automatic_reset_cannot_be_counted_as_a_valid_transition():
    import numpy as np

    adapter = make_adapter(task_config())
    try:
        adapter.reset(9)
        adapter.env.sim.data._data.qvel[0] = 1e12
        result = adapter.step(np.r_[np.zeros(6), -1.0])
        assert result.truncated and not result.success
        assert not result.diagnostics["household"]["physics_valid"]
        with pytest.raises(RuntimeError, match="Reset"):
            adapter.step(np.r_[np.zeros(6), -1.0])
    finally:
        adapter.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in contact-feedback movement"
)
def test_movement_records_pose_controller_state_and_preserves_support(tmp_path):
    import numpy as np
    from robogogogo.workbench.episodes import Episode

    from roboscenario.household_trials import run_trial

    receipt = run_trial(task_config(asset="story-book", goal="move"), 4101, tmp_path / "book")
    assert receipt["passed"] and receipt["move_passed"]
    episode = Episode(tmp_path / "book" / "episode.rwepisode")
    assert episode.data["state"].shape == (episode.steps + 1, 83)
    assert np.isfinite(episode.data["state"]).all()
    final = receipt["trace"][-1]
    assert final["move_progress_m"] >= 0.15 and final["move_side_error_m"] < 0.08
    assert final["external_support"] and final["released"] and final["upright_cos"] > 0.906


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in safe approach to furniture"
)
def test_chair_is_not_struck_during_the_precontact_approach():
    import numpy as np

    from roboscenario.household_move_controller import HouseholdMoveController

    adapter = make_adapter(task_config("bedroom", "desk-chair", "move"))
    try:
        adapter.reset(5101)
        controller = HouseholdMoveController(adapter.env)
        for _ in range(150):
            action = controller.action()
            if controller.stage not in ("settle", "above", "contact"):
                break
            result = adapter.step(action)
            sample = result.diagnostics["household"]
            assert sample["physics_valid"]
            assert (
                np.linalg.norm(np.asarray(sample["position"])[:2] - adapter.env.start_position[:2])
                < 0.01
            )
    finally:
        adapter.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in full robot setup geometry"
)
@pytest.mark.parametrize("asset", ["alarm-clock", "bedroom-basket", "desk-chair"])
def test_initial_robot_does_not_penetrate_furniture(asset):
    adapter = make_adapter(
        task_config("bedroom", asset, "move" if asset == "desk-chair" else "lift")
    )
    try:
        adapter.reset(4101)
        model, data = adapter.env.sim.model._model, adapter.env.sim.data._data
        hits = []
        for c in data.contact[: data.ncon]:
            names = [model.geom(g).name or "" for g in (c.geom1, c.geom2)]
            is_robot = [n.startswith(("robot0_", "gripper0_")) for n in names]
            if sum(is_robot) == 1 and c.dist < -0.001:
                other = names[1 if is_robot[0] else 0]
                if other not in ("floor", "robot_station_pedestal"):
                    hits.append((names, float(c.dist)))
        assert not hits, hits
    finally:
        adapter.close()


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in native storage controller"
)
def test_storage_joint_actions_record_physical_motion_and_reject_passive_credit(tmp_path):
    import numpy as np
    from robogogogo.workbench.episodes import Episode

    from roboscenario.household_trials import run_trial

    config = task_config("bedroom", "nightstand-right-top", "open")
    for policy in ("scripted", "zero"):
        result = run_trial(config, 4101, tmp_path / policy, policy)
        episode = Episode(tmp_path / policy / "episode.rwepisode")
        assert episode.data["state"].shape == (episode.steps + 1, 74)
        assert episode.data["action"].shape == (episode.steps, 8)
        assert result["passed"] is (policy == "scripted")
        assert result["fixture_passed"] is (policy == "scripted")
        assert all(
            d["household"]["physics_valid"] and not d["household"]["manual_assistance"]
            for d in episode.diagnostics
        )
        if policy == "scripted":
            assert result["fixture_fraction"] >= 0.85
            assert result["fixture_travel"] > 0.30
            assert result["trace"][-1]["handle_distance_m"] >= 0.08
            assert result["trace"][-1]["released"]
        else:
            assert result["fixture_fraction"] < 0.05
            assert np.max(abs(episode.data["action"][:, :-1])) == 0


@pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="Opt-in scratch IK boundary"
)
def test_future_fixture_pose_checks_cannot_move_the_live_scene():
    import numpy as np

    from roboscenario.household_ik import pose_cost

    adapter = make_adapter(task_config("bedroom", "nightstand-right-top", "open"))
    try:
        adapter.reset(4101)
        env, data = adapter.env, adapter.env.sim.data._data
        before = data.qpos.copy(), data.qvel.copy(), env.sim.model._model.body_pos.copy()
        arm = env.robots[0].part_controllers["right"]
        details = pose_cost(
            env,
            arm.ref_pos,
            arm.ref_ori_mat,
            joint_positions={env.fixture_joint_name: env.fixture_goal},
            return_details=True,
        )
        json.dumps(details, allow_nan=False)
        assert np.array_equal(data.qpos, before[0])
        assert np.array_equal(data.qvel, before[1])
        assert np.array_equal(env.sim.model._model.body_pos, before[2])
        assert not np.any(data.xfrc_applied) and not np.any(data.qfrc_applied)
    finally:
        adapter.close()
