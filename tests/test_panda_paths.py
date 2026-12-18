"""Replay synthetic paths, including short attempts, failures and restarts."""

import json
from hashlib import sha256

import numpy as np
import pytest

from roboscenario import PandaScene, audit_paths, generate_paths, load_path, panda_rollout, vla
from roboscenario.__main__ import main
from roboscenario.vla_review import review

pytest.importorskip("numba")


def test_save_live_attempt_and_read_masked_short_chunk(tmp_path):
    scene = PandaScene(seed=5111, goal="still")
    path = tmp_path / "vla" / "hold"
    with pytest.raises(ValueError, match="six"):
        scene.save(path)
    assert not path.exists()
    scene.hold(steps=7)
    result = scene.save(path)
    assert result["training_steps"] == 7 and result["frames_per_view"] == 8
    assert audit_paths(path) == result
    with pytest.raises(FileExistsError, match="fresh"):
        scene.save(path)
    doc = vla.manifest(path)
    key = next(iter(doc["episodes"]))
    assert doc["episodes"][key]["path_seed"] is None
    assert len(review(tmp_path, "/api/vla/hold/" + key)["images"]) == 8
    initial, commands = load_path(path, key)
    assert initial.steps == 0 and commands.shape == (7, 4)
    finished, commands = load_path(path, key, frame=7)
    assert finished.steps == 7 and commands.shape == (0, 4)
    assert finished.score() == scene.score()
    for frame in (-1, True, 8):
        with pytest.raises(ValueError, match="frame"):
            load_path(path, key, frame=frame)
    with pytest.raises(ValueError, match="Unknown path"):
        load_path(path, "../other")
    samples = list(vla.training_samples(path, chunk_size=10))
    assert len(samples) == 7 and samples[-1]["action_mask"].sum() == 1
    assert not samples[-1]["action"][1:].any()
    assert samples[-1]["inputs"]["instruction"] == "Keep still."
    offline = vla.TrainingSet(path)
    assert offline.summary()["training_steps"] == 7
    np.testing.assert_array_equal(
        offline[0]["inputs"]["tcp"], scene.trace()["tcp"][:-1].astype("f")
    )


def _vary(scene, seed):
    if scene.goal == "still":
        scene.hold(steps=11)
    else:
        scene.follow(scene.sample_path(seed, grip=0.5 if seed % 2 else 12))


def test_matched_paths_and_reserved_goal(tmp_path):
    path = tmp_path / "vla" / "program"
    result = generate_paths(
        path,
        seed=5112,
        goals=["red-blue", "green-orange", "still"],
        paths=2,
        path_seed=4,
        reserved_goal="green-orange",
        program=_vary,
        workers=2,
    )
    assert result["episodes"] == 5 and result["failure"] == 2
    assert result["training_episodes"] == 2 and result["training_steps"] == 103
    assert not (path / "progress.json").exists()
    assert main(["vla", "audit-paths", str(path)]) == 0
    doc = vla.manifest(path)
    rows = doc["episodes"]
    assert len({row["start"] for row in rows.values()}) == 1
    assert len({row["view_start"] for row in rows.values()}) == 1
    assert len({row["sha256"] for row in rows.values()}) == 5
    assert all(row["split"] == "test" for row in rows.values() if row["goal"] == "green-orange")
    assert vla.coverage(path)["training_transfer_steps"] == 92
    spread = vla.path_diversity(path)
    assert spread["training_movements"] == 1
    assert spread["comparisons"] == 0 and spread["peak_separation_mm"] is None
    train = vla.TrainingSet(path)
    assert train.summary()["sources"][0]["episodes"] == [
        "layout-5112-red-blue-p0",
        "layout-5112-still-p0",
    ]
    assert [len(e["action"]) for e in train] == [92, 11]
    assert all(set(e) == {"inputs", "action"} for e in train)
    # Stop before the weak grip, keeping the actions that led to that observation.
    key = "layout-5112-red-blue-p1"
    scene, rest = load_path(path, key, frame=16)
    assert scene.steps == 16 and rest.shape == (76, 4)
    assert rest[0, 3] == 0.5
    rest[rest[:, 3] > 0, 3] = 12
    scene.follow(rest)
    assert scene.score()["success"]
    branch = tmp_path / "branch"
    assert scene.save(branch)["training_steps"] == 92
    assert audit_paths(branch)["success"] == 1
    assert load_path(path, key, frame=16)[1][0, 3] == 0.5
    scene.reset(goal="green-orange")
    scene.hold(steps=10)
    with pytest.raises(ValueError, match="held-out"):
        scene.save(tmp_path / "leak", split="train")
    key = "layout-5112-red-blue-p1"
    file = path / "evaluation" / (key + ".npz")
    with np.load(file) as data:
        trace = dict(data)
    trace["body_position"][50, 0, 0] += 0.01
    np.savez_compressed(file, **trace)
    rows[key]["evaluation_sha256"] = sha256(file.read_bytes()).hexdigest()
    (path / "manifest.json").write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="body_position replay mismatch"):
        audit_paths(path)
    with pytest.raises(ValueError, match="body_position replay mismatch"):
        load_path(path, key, frame=50)


def test_path_diversity_ignores_pauses_and_counts_duplicate_programs(tmp_path, capsys):
    short = [[0, 0, 0], [0.5, 0, 0], [0.5, 0.5, 0]]
    paused = [short[0]] * 6 + [[0.4, 0, 0]] + short[1:] + [short[-1]]
    np.testing.assert_allclose(vla._spatial_path(short), vla._spatial_path(paused), atol=1e-12)
    assert not vla._spatial_path([short[0]] * 9).any()

    def repeat_first_path(scene, seed):
        scene.follow(scene.sample_path(max(0, seed - 1)))

    path = tmp_path / "routes"
    summary = generate_paths(
        path, seed=5112, goals="red-blue", paths=3, program=repeat_first_path, size=32
    )
    assert summary["success"] == 3
    assert main(["vla", "diversity", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["training_movements"] == 3
    assert result["layout_goals"] == result["repeated_layout_goals"] == 1
    assert result["duplicate_control_sequences"] == 1
    assert result["comparisons"] == 2
    assert result["peak_separation_mm"]["min"] == 0
    assert result["peak_separation_mm"]["max"] > 1
    file = path / "trajectories" / "layout-5112-red-blue-p1.npz"
    file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        vla.path_diversity(path)


def test_resume_rechecks_completed_records_and_retries_errors(tmp_path):
    path = tmp_path / "interrupted"
    calls = []

    def program(scene, seed):
        calls.append(seed)
        if calls == [0, 1]:
            raise ValueError("incomplete")
        scene.hold(steps=8 + seed)

    config = dict(seed=5222, train=1, test=1, goals="still", program=program, paths=1)
    with pytest.raises(RuntimeError, match="incomplete"):
        generate_paths(path, **config)
    assert not (path / "manifest.json").exists()
    rows = json.loads((path / "progress.json").read_text())["episodes"]
    assert [r["status"] for r in rows.values()] == ["success", "error"]
    with pytest.raises(ValueError, match="same path generation plan"):
        generate_paths(path, resume=True, **{**config, "seed": 5000})
    result = generate_paths(path, resume=True, **config)
    assert calls == [0, 1, 1]
    assert result["success"] == 2 and result["training_steps"] == 8
    assert generate_paths(path, resume=True, **config) == result
    assert calls == [0, 1, 1]
    manifest = path / "manifest.json"
    doc = json.loads(manifest.read_text())
    doc["episodes"]["layout-5223-still-p0"]["path_seed"] = 20
    manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="identity"):
        vla.manifest(path)


def test_invalid_schedule_fails_before_collection(tmp_path):
    dest = tmp_path / "invalid"
    for config in (
        dict(goals=["red-blue"] * 2),
        dict(goals="unknown"),
        dict(test=-1),
        dict(paths=0),
        dict(workers=0),
        dict(reserved_goal="still"),
        dict(views=[]),
    ):
        with pytest.raises(ValueError):
            generate_paths(dest, **config)
        assert not dest.exists()


def test_program_path_evaluation_does_not_duplicate_teachers_or_copy_their_duration(tmp_path):
    dataset = tmp_path / "vla" / "paths"
    run = tmp_path / "policies" / "policy"

    def short_stop(scene, seed):
        scene.hold(steps=6 + seed)

    report = generate_paths(
        dataset,
        seed=6012,
        goals=["green-orange", "still"],
        paths=3,
        reserved_goal="green-orange",
        train=0,
        test=1,
        program=short_stop,
    )
    assert report["episodes"] == 4 and report["failure"] == 3
    seen = []

    def factory():
        def predict(obs):
            assert obs["rgb"] == {}
            seen.append(obs["instruction"])
            return np.tile(np.r_[obs["tcp"], 0], (92, 1))

        return predict

    result = panda_rollout.evaluate(
        dataset, run, factory=factory, name="State only", views=[], replan_every=92
    )
    assert len(seen) == 2 and result["episodes"] == 2 and result["error"] == 0
    assert result["groups"]["reserved"]["failure"] == 1
    assert result["groups"]["hold"]["success"] == 1
    assert main(["vla", "replay-policy", str(dataset), str(run)]) == 0
    with np.load(run / "traces" / "layout-6012-still-p0.npz") as trace:
        assert trace["action"].shape == (92, 4)
        assert trace["rgb"].shape == (93, 2, 96, 96, 3)
    with pytest.raises(ValueError, match="separate source"):
        panda_rollout.evaluate(
            dataset, dataset, tmp_path / "other", factory=factory, name="Bad source"
        )

    # The viewer matches the dataset and every reset. It must never silently
    # substitute a teacher path, even for identical instructions.
    (run.parent / "link").symlink_to(run, target_is_directory=True)
    other = run.parent / "different"
    other.mkdir()
    meta = json.loads((run / "manifest.json").read_text())
    (other / "manifest.json").write_text(json.dumps({**meta, "dataset_sha256": "0" * 64}))
    url = "/api/vla/paths"
    runs = review(tmp_path, url)["policies"]
    assert list(runs) == ["policy"]
    assert runs["policy"]["summary"] == result and runs["policy"]["views"] == []
    key = "layout-6012-green-orange-p0"
    row = runs["policy"]["episodes"][key]
    assert row["status"] == "failure" and not row["training"]
    assert row["measurements"] == meta["episodes"][key]["measurements"]
    for name in ["link", "different", "..", "missing"]:
        with pytest.raises(ValueError):
            review(tmp_path, f"{url}/policy/{name}/{key}")
    trace_url = f"{url}/policy/policy/{key}"
    with pytest.raises(ValueError, match="Missing policy trace"):
        review(tmp_path, trace_url[:-1] + "1")
    policy = review(tmp_path, trace_url)
    assert policy["visibility"] is None
    assert len(policy["action"]) == 92 and len(policy["images"]) == 93
    assert len(review(tmp_path, f"{url}/{key}")["action"]) == 6
    branch, tail = load_path(dataset, key, frame=40, policy=run)
    assert branch.steps == 40 and tail.shape == (52, 4)
    branch.follow(tail)
    assert branch.score() == row["measurements"]
    with pytest.raises(ValueError, match="held-out"):
        branch.save(tmp_path / "leak", split="development")
    saved = tmp_path / "saved"
    branch.save(saved)
    assert vla.manifest(saved)["schedule"]["layouts"]["test"] == 1
    (run / "traces" / (key + ".npz")).write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        review(tmp_path, trace_url)
