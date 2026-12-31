"""The training copy retains every control interval and camera, in order."""

import io
import json
from hashlib import sha256
from zipfile import ZipFile

import numpy as np
import pytest

from roboscenario import lerobot_export as lr


def _episode(path, uid, *, ticks=25, cameras=("onboard", "wrist"), mode=None, torso_locked=False):
    pairs = []
    with ZipFile(path, "w") as archive:
        for i in range(3):
            frames = {}
            for cam, color in zip(cameras, [40, 180], strict=True):
                frames[cam + "_rgb"] = np.full((160, 224, 3), color + i * 10, np.uint8)
                depth = np.full((160, 224), i + 1, np.float32)
                depth[0, :3] = [np.nan, np.inf, 18.0]
                frames[cam + "_depth_m"] = depth
            obs = io.BytesIO()
            np.savez(obs, q=np.arange(12) + i, v=-np.arange(12), **frames)
            act = io.BytesIO()
            commands = np.arange(300).reshape(25, 12) + 300 * i
            if torso_locked:
                commands[:, :3] = 0
            np.save(act, commands)
            pairs.append(
                dict(
                    observation=f"{i}.npz",
                    action=f"{i}.npy",
                    tick=i * ticks,
                    end_tick=(i + 1) * ticks,
                )
            )
            archive.writestr(f"{i}.npz", obs.getvalue())
            archive.writestr(f"{i}.npy", act.getvalue())
        meta = dict(
            format="roboscenario.vla-pairs/1",
            trial=uid,
            passed=True,
            robot="mobile_panda",
            action="joint_effort",
            control_hz=250,
            joints=[f"j{i}" for i in range(12)],
            instruction="Close " + uid,
            cameras=cameras,
            pairs=pairs,
            seed=7,
        )
        if mode:
            joints = ["left_wheel", "right_wheel", "torso", *[f"joint{i}" for i in range(1, 8)]]
            joints += ["finger_joint1", "finger_joint2"]
            meta.update(joints=joints, action_mode=mode, active_actions="active_actions.npy")
            if torso_locked:
                meta["torso_locked"] = True
            meta.update(lr.action_columns(mode, joints, torso_locked=torso_locked))
            values = np.arange(900).reshape(75, 12)
            with archive.open(meta["active_actions"], "w") as stream:
                np.save(stream, values[:, meta["active_indices"]], allow_pickle=False)
        archive.writestr("manifest.json", json.dumps(meta))


def test_time_major_efforts_and_depth(tmp_path):
    _episode(tmp_path / "one.zip", "one")
    for episode in lr._archives(tmp_path):
        meta = json.loads(episode.read("manifest.json"))
        features = lr._features(lr._contract(meta))
        assert features["action"]["names"][12] == "tick_01.j0"
        frame = lr._frame(episode, meta, 1, meta["pairs"][1])
        np.testing.assert_array_equal(frame["action"], np.arange(300, 600))
        np.testing.assert_array_equal(
            frame["observation.state"], np.r_[np.arange(12) + 1, -np.arange(12)]
        )
        assert frame["observation.images.wrist"][0, 0, 0] == 190
        np.testing.assert_array_equal(frame["observation.depth.onboard"][0, 0, :4], [0, 0, 0, 2])
        with pytest.raises(ValueError, match="Nonconsecutive"):
            lr._frame(episode, meta, 1, meta["pairs"][2])


@pytest.mark.parametrize(
    "mode,width,locked",
    [("arm_only", 9, True), ("arm_only", 10, False), ("arm_and_base", 12, False)],
)
def test_active_commands_must_match_native_efforts(tmp_path, mode, width, locked):
    path = tmp_path / "episode.zip"
    _episode(path, "one", mode=mode, torso_locked=locked)
    with ZipFile(path) as episode:
        meta = json.loads(episode.read("manifest.json"))
        with pytest.raises(ValueError, match="columns"):
            lr._active_commands(episode, dict(meta, active_indices=meta["active_indices"][::-1]))
        active = lr._active_commands(episode, meta)
        assert active.shape == (75, width)
        assert meta["active_joints"] == meta["joints"][-width:]
        assert "active_actions" not in meta
        pair = meta["pairs"][1]
        lr._frame(episode, meta, 1, pair, active)
        active[25, 1] += 1
        with pytest.raises(ValueError, match="differ from the replay"):
            lr._frame(episode, meta, 1, pair, active)


def test_reject_wrong_mount_and_do_not_overwrite(tmp_path):
    path = tmp_path / "front.zip"
    _episode(path, "one", cameras=("front", "wrist"))
    out = tmp_path / "training"
    with pytest.raises(ValueError, match="onboard"):
        lr.export(lr._archives(path), out)
    assert not out.exists()
    with pytest.raises(ValueError, match="No eligible"):
        lr.export([], out)
    out.mkdir()
    with pytest.raises(FileExistsError):
        lr.export([], out)


def test_duplicate_trial_leaves_no_partial_dataset(tmp_path, monkeypatch):
    from types import SimpleNamespace

    _episode(tmp_path / "one.zip", "same")
    _episode(tmp_path / "two.zip", "same")
    writer = SimpleNamespace(
        add_frame=lambda frame: None, save_episode=lambda: None, finalize=lambda: None
    )
    monkeypatch.setattr(lr, "_writer", lambda *args: writer)
    out = tmp_path / "training"
    with pytest.raises(ValueError, match="Duplicate trial"):
        lr.export(lr._archives(tmp_path), out)
    assert not out.exists()


def test_split_groups_join_repeats_across_assets_and_keep_independent_trials():
    def entry(actions, **meta):
        return dict(actions_sha256=actions, source=meta)

    episodes = [
        entry("a", task="make_coffee", seed=3402, start_group="original"),
        entry("b", task="make_coffee", seed=3403, start_group="island"),
        entry("c", task="make_coffee", seed=3402, start_group="new"),
        entry("d", task="brew_espresso", seed=3402, start_group="tray"),
        entry("e", task="other", seed=0, start_group="new"),
        entry("d", task="another", seed=0, start_group="original"),
        entry("f"),
        entry("g"),
    ]
    assert lr._split_groups(episodes) == [[0, 2, 3, 4, 5], [1], [6], [7]]
    assert lr._split_groups(episodes[1:5]) == [[0], [1, 3], [2]]
    assert lr._split_groups([]) == []


def test_sdk_reads_multi_episode_export(tmp_path):
    sdk = pytest.importorskip("lerobot.datasets.lerobot_dataset")
    bundle = tmp_path / "vla.zip"
    with ZipFile(bundle, "w") as archive:
        for name, mode in [("one", "arm_only"), ("two", "arm_and_base"), ("three", "arm_only")]:
            path = tmp_path / (name + ".zip")
            _episode(path, name, mode=mode, torso_locked=name == "three")
            archive.write(path, path.name)
    out = tmp_path / "training"
    assert lr.main(["--pairs", str(bundle), "--output", str(out)]) == 0
    meta = json.loads((out / "meta/roboscenario.json").read_text())
    assert meta["action_shape"] == [25, 12]
    assert [e["source"]["trial"] for e in meta["episodes"]] == ["one", "two", "three"]
    assert meta["episodes"][2]["source"]["torso_locked"] is True
    for index, width in enumerate([10, 12, 9]):
        source = meta["episodes"][index]["source"]
        assert "active_actions" not in source
        assert source["active_indices"] == list(range(12 - width, 12))
        assert source["active_joints"] == meta["joints"][-width:]
    assert meta["episodes"][0]["invalid_depth_pixels"] == {"onboard": 9, "wrist": 9}
    ds = sdk.LeRobotDataset(meta["repo_id"], root=out, video_backend="pyav", depth_output_unit="m")
    assert len(ds) == 9 and ds.num_episodes == 3
    np.testing.assert_array_equal(ds[6]["action"].numpy().reshape(25, 12)[:, :3], 0)
    for episode in meta["episodes"]:
        start = episode["episode_index"] * 3
        labels = np.stack([ds[i]["action"].numpy() for i in range(start, start + 3)])
        assert episode["actions_sha256"] == sha256(labels.astype("<f4").tobytes()).hexdigest()
    assert meta["split_groups"] == [[0, 1], [2]]
    assert ds[2]["task"] == "Close one" and ds[3]["task"] == "Close two"
    assert ds[3]["timestamp"].item() == 0
    np.testing.assert_array_equal(ds[2]["action"].numpy(), np.arange(600, 900))
    assert ds[3]["observation.images.wrist"].mean().item() == pytest.approx(180 / 255, abs=0.02)
    assert ds[2]["observation.depth.onboard"][0, 100, 100].item() == pytest.approx(3, abs=0.0013)
    with pytest.raises(ValueError, match="9 video frames for 10 training rows"):
        lr._check_video_lengths(out, 10)


def test_select_recorded_asset_revision_without_relabelling_old_data(tmp_path):
    for i, revision in enumerate([None, "a" * 40, "b" * 40]):
        with ZipFile(tmp_path / f"{i}.zip", "w") as archive:
            meta = {"trial": i}
            if revision:
                meta["runtime"] = {"roboassets": {"commit": revision}}
            archive.writestr("manifest.json", json.dumps(meta))

    def ids(revision):
        return [
            json.loads(z.read("manifest.json"))["trial"]
            for z in lr._selected_archives(tmp_path, revision)
        ]

    assert ids(None) == [0, 1, 2]
    assert ids("unknown") == [0]
    assert ids("b" * 40) == [2]
    assert not ids("c" * 40)


def test_workspace_revision_filter_skips_other_exports(monkeypatch, tmp_path):
    from roboscenario import workspace_runs

    rows = [
        {"id": name, "vla": True, "runtime": {"roboassets": {"commit": name * 40}}}
        for name in ("a", "b")
    ]
    rows.append({"id": "old", "vla": True})
    monkeypatch.setattr(workspace_runs, "history", lambda _: rows)
    exported = []

    def read_pairs(root, uid):
        exported.append(uid)
        return {"trial": uid}, iter(())

    monkeypatch.setattr(workspace_runs, "vla_pairs", read_pairs)
    assert len(list(lr._workspace(tmp_path, "a" * 40))) == 1
    assert exported == ["a"]


def test_activity_selection_uses_task_ids_and_respects_asset_revision(tmp_path, monkeypatch):
    from roboscenario import workspace_runs

    rows = []
    for trial, task, revision in (
        ("a", "set_cutlery", "0"),
        ("b", "lift", "0"),
        ("c", "stir_and_cover_soup", "1"),
        ("d", None, "0"),
    ):
        meta = {"trial": trial, "task": task, "runtime": {"roboassets": {"commit": revision * 40}}}
        rows.append(dict(meta, id=trial, vla=True))
        with ZipFile(tmp_path / f"{trial}.zip", "w") as z:
            z.writestr("manifest.json", json.dumps(meta))

    def trials(episodes):
        return [json.loads(z.read("manifest.json"))["trial"] for z in episodes]

    assert trials(lr._selected_archives(tmp_path, None, activities=True)) == ["a", "c"]
    assert trials(lr._selected_archives(tmp_path, "1" * 40, activities=True)) == ["c"]
    rows.append(dict(rows[0], id="failed", vla=False))
    monkeypatch.setattr(workspace_runs, "history", lambda _: rows)
    exported = []

    def read_pairs(root, uid):
        exported.append(uid)
        return {"trial": uid}, iter(())

    monkeypatch.setattr(workspace_runs, "vla_pairs", read_pairs)
    assert [m["trial"] for m, _ in lr._workspace(tmp_path, "0" * 40, activities=True)] == ["a"]
    assert exported == ["a"]


def test_route_selection_filters_before_export_and_keeps_repeats(tmp_path, monkeypatch):
    from roboscenario import workspace_runs

    rows = []
    for trial, task, revision in (
        ("a", "prepare_breakfast", "0"),
        ("b", "heat_breakfast", "0"),
        ("c", "clean_after_dinner", "0"),
        ("d", "prepare_breakfast", "1"),
        ("e", "prepare_breakfast", "0"),
        ("f", None, "0"),
    ):
        meta = {"trial": trial, "task": task, "runtime": {"roboassets": {"commit": revision * 40}}}
        rows.append(dict(meta, id=trial, vla=True))
        with ZipFile(tmp_path / f"{trial}.zip", "w") as z:
            z.writestr("manifest.json", json.dumps(meta))

    selected = []
    exported = []

    def read_pairs(root, uid):
        exported.append(uid)
        return {"trial": uid}, iter(())

    def collect(episodes, output, repo_id):
        for episode in episodes:
            meta = (
                json.loads(episode.read("manifest.json"))
                if isinstance(episode, ZipFile)
                else episode[0]
            )
            selected.append(meta["trial"])
        return {"episodes": len(selected)}

    monkeypatch.setattr(workspace_runs, "history", lambda _: rows[::-1])
    monkeypatch.setattr(workspace_runs, "vla_pairs", read_pairs)
    monkeypatch.setattr(lr, "export", collect)
    args = [
        "--task",
        "prepare_breakfast",
        "--task",
        "clean_after_dinner",
        "--assets-revision",
        "0" * 40,
        "--output",
        str(tmp_path / "unused"),
    ]
    for option in ("--pairs", "--workspace"):
        selected.clear()
        assert lr.main([option, str(tmp_path), *args]) == 0
        assert selected == ["a", "c", "e"]
    assert exported == ["a", "c", "e"]
    with pytest.raises(SystemExit, match="2"):
        lr.main(["--activities", *args])


def test_report_export_uses_exact_trials_in_report_order(tmp_path, monkeypatch):
    from roboscenario import routines, workspace_runs

    report = tmp_path / "household.json"
    report.write_text(json.dumps({"assets_revision": "f" * 40}))
    entries = [
        dict(episode=uid, task=task, capture_sha256=uid * 64, observation_action_pairs=1)
        for uid, task in (("b", "fill_cup"), ("a", "prepare_breakfast"), ("c", "fill_cup"))
    ]
    monkeypatch.setattr(routines, "recorded_stages", lambda root, doc: entries)
    monkeypatch.setattr(workspace_runs, "history", lambda _: pytest.fail("Reselected trials"))
    exported = []

    def read_pairs(root, uid):
        assert root == tmp_path / "pickups"
        exported.append(uid)
        return dict(trial=uid, source_sha256=uid * 64, pairs=[{}]), iter(())

    def consume(episodes, *_):
        return {"episodes": sum(1 for _ in episodes)}

    monkeypatch.setattr(workspace_runs, "vla_pairs", read_pairs)
    monkeypatch.setattr(lr, "export", consume)
    args = ["--workspace", str(tmp_path), "--routine-report", str(report), "--output", "unused"]
    assert lr.main(args) == 0
    assert exported == ["b", "a", "c"]
    exported.clear()
    assert lr.main([*args, "--task", "fill_cup"]) == 0
    assert exported == ["b", "c"]
    for extra in (["--assets-revision", "0" * 40], ["--task", "unknown"], ["--activities"]):
        with pytest.raises(SystemExit, match="2"):
            lr.main([*args, *extra])
    entries[-1]["capture_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="changed"):
        list(lr._reported(tmp_path, report, None, ()))


def test_workspace_stream_matches_zip_and_checks_delayed_observations(tmp_path, monkeypatch):
    from roboscenario import workspace_runs

    uid = "b" * 32
    folder = tmp_path / "pickups"
    root = folder / "episodes" / uid

    def write(name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return sha256(path.read_bytes()).hexdigest()

    path = tmp_path / "basis.zip"
    _episode(path, uid, mode="arm_and_base")
    with ZipFile(path) as archive:
        basis = json.loads(archive.read("manifest.json"))
        trial = {k: basis[k] for k in ("robot", "action", "instruction", "control_hz", "joints")}
        frames = []
        actions = np.empty((0, 12))
        for i in range(4):
            tick = 25 * i
            name = f"000/{tick:06}.npz"
            file = root / "observations" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            if i < 3:
                pair = basis["pairs"][i]
                with np.load(io.BytesIO(archive.read(pair["observation"]))) as state:
                    obs = dict(state)
            np.savez(file, previous_action=actions, **obs)
            frames.append(
                dict(file=name, tick=tick, observation_sha256=sha256(file.read_bytes()).hexdigest())
            )
            if i < 3:
                actions = np.load(io.BytesIO(archive.read(pair["action"])))
    trial.update(outcome=dict(passed=True), start_group="test", frames=frames)
    source = write("source/manifest.json", {"runtime": {}})
    capture = write("manifest.json", dict(source_sha256=source, trials=[trial]))
    row = dict(
        id=uid,
        created=1,
        channels=list(obs),
        passed=True,
        scene="one_wall",
        task="fill_cup",
        method="joint_effort",
        robot="mobile_panda",
        control="teacher",
        action_mode="arm_and_base",
        capture_sha256=capture,
    )
    write("summary.json", row)
    with ZipFile(io.BytesIO(workspace_runs.export(folder, uid, "vla"))) as z:
        expected, frames = lr._training_frames(z)
        reference = list(frames)
    monkeypatch.setattr(workspace_runs, "export", lambda *args: pytest.fail("Materialized a ZIP"))
    (episode,) = lr._workspace(tmp_path)
    meta, stream = lr._training_frames(episode)
    assert meta == expected
    for i, (direct, zipped) in enumerate(zip(stream, reference, strict=True)):
        assert direct.keys() == zipped.keys()
        for key in zipped:
            np.testing.assert_array_equal(direct[key], zipped[key])
        np.testing.assert_array_equal(direct["action"], np.arange(300) + i * 300)
        np.testing.assert_array_equal(direct["observation.state"][:12], np.arange(12) + i)
    assert len(reference) == 3
    # A complete read must check the final observation, even though it is
    # only used for the last action block. Earlier pairs can be read first.
    file.write_bytes(b"changed")
    _, stream = lr._training_frames(workspace_runs.vla_pairs(folder, uid))
    next(stream)
    next(stream)
    with pytest.raises(ValueError, match="changed recording"):
        next(stream)
