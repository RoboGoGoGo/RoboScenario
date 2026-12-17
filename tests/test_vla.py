"""Check data boundaries, calibration, split integrity and real Panda replay."""

import json

import numpy as np
import pytest

from roboscenario import panda_physics as panda
from roboscenario import panda_rollout, panda_vla, vla
from roboscenario.__main__ import main
from roboscenario.camera_rig import View, panda_views


@pytest.fixture(scope="module")
def paired(tmp_path_factory):
    # The complete native trial uses the Panda extra. No renderer or GPU setup.
    pytest.importorskip("numba")
    root = tmp_path_factory.mktemp("paired")
    source, dest = root / "source", root / "vla"
    panda.collect(
        source,
        panda.plan(9250, 1, 1, revision=3),
        96,
        compliant_pads=True,
        reserved_goal="green-orange",
    )
    assert main(["vla", "export", str(source), str(dest)]) == 0
    return source, dest


def test_independent_control_and_command_replay(paired, tmp_path):
    source, dest = paired
    path = tmp_path / "hold"
    observed = []

    def factory():
        calls = []
        observed.append(calls)

        def policy(obs):
            assert set(obs) == set(vla.CONTRACT["inputs"])
            assert list(obs["rgb"]) == ["wrist"]
            assert obs["q"].dtype == np.float32
            calls.append(obs["instruction"])
            obs["q"].fill(np.nan)
            obs["rgb"]["wrist"].fill(0)
            return np.tile(np.r_[obs["tcp"], 0], (16, 1))

        return policy

    options = dict(factory=factory, name="Fixed hand", views=["wrist"], replan_every=16)
    with pytest.raises(ValueError, match="No development"):
        panda_rollout.evaluate(source, dest, path, split="development", **options)
    result = panda_rollout.evaluate(source, dest, path, **options)
    assert result["success"] == 1 and result["failure"] == 4 and result["error"] == 0
    assert result["groups"]["hold"]["success"] == 1
    assert result["groups"]["reserved"]["failure"] == 1
    assert len(observed) == 5 and all(len(calls) == 6 for calls in observed)
    assert {calls[0] for calls in observed} == set(panda.CHOICES.values())
    run = panda_rollout.manifest(dest, path)
    assert all(k.startswith("layout-9251-") for k in run["episodes"])
    with pytest.raises(FileExistsError, match="fresh"):
        panda_rollout.evaluate(source, dest, path, **options)
    assert main(["vla", "replay-policy", str(source), str(dest), str(path)]) == 0
    assert panda_rollout.replay(source, dest, path, factory=factory) == result
    key = next(iter(run["episodes"]))
    file = path / "traces" / f"{key}.npz"
    with np.load(file, allow_pickle=False) as data:
        assert data["rgb"].shape == (93, 2, 96, 96, 3)
        assert data["rgb"][:, 1].any() and np.isfinite(data["q"]).all()
    file.write_bytes(file.read_bytes() + b"!")
    with pytest.raises(ValueError, match="checksum"):
        panda_rollout.replay(source, dest, path)
    run["episodes"].pop(key)
    (path / "manifest.json").write_text(json.dumps(run))
    with pytest.raises(ValueError, match="dataset or split"):
        panda_rollout.manifest(dest, path)


def test_invalid_policy_results_count_as_errors(paired, tmp_path):
    source, dest = paired

    def factory():
        return lambda obs: np.full(4, np.nan)

    path = tmp_path / "errors"
    result = panda_rollout.evaluate(source, dest, path, name="Bad action", factory=factory)
    assert result["error"] == 5 and result["failure"] == result["success"] == 0
    assert all(
        "finite" in r["error"] for r in panda_rollout.manifest(dest, path)["episodes"].values()
    )
    with pytest.raises(ValueError, match="errors"):
        panda_rollout.replay(source, dest, path)


def test_verified_export_preserves_failures_and_measured_starts(paired):
    source, dest = paired
    report = panda_vla.audit(source, dest)
    assert report == {
        "episodes": 12,
        "success": 10,
        "failure": 2,
        "views": ["front", "wrist"],
        "frames_per_view": 12 * 93,
        "training_episodes": 4,
        "training_steps": 4 * 92,
    }
    doc = vla.manifest(dest)
    records = doc["episodes"]
    assert len({e["view_start"] for e in records.values()}) == 2
    for key, row in records.items():
        assert row["control"] == key.endswith("-weak")
        assert row["status"] == ("failure" if row["control"] else "success")
        assert (row["split"] == "test") == (
            key.startswith("layout-9251-") or key.endswith("-green-orange")
        )
    name = "layout-9250-red-blue.npz"
    with (
        np.load(source / name) as raw,
        np.load(dest / "trajectories" / name) as data,
        np.load(dest / "evaluation" / name) as aux,
    ):
        assert set(data.files) == {"time", "action", "q", "v", "tcp", "rgb"}
        assert set(aux.files) == {"instance", "depth_m", "camera_to_world_cv"}
        np.testing.assert_array_equal(data["rgb"][:, 0], raw["rgb"])
        np.testing.assert_array_equal(aux["depth_m"][:, 0], raw["depth"])
        np.testing.assert_array_equal(aux["instance"][:, 0], raw["instance"])
        assert data["rgb"].shape == (93, 2, 96, 96, 3)
        poses = aux["camera_to_world_cv"]
        assert poses.shape == (93, 2, 4, 4)
        np.testing.assert_array_equal(poses[:, 0], np.broadcast_to(poses[0, 0], (93, 4, 4)))
        assert np.ptp(poses[:, 1, 2, 3]) > 0.085
        assert np.all(np.any(aux["instance"][:, 1] == 10, axis=(1, 2)))
    with pytest.raises(FileExistsError, match="fresh"):
        panda_vla.export(source, dest)


def test_current_observation_action_alignment_and_padding(paired):
    source, dest = paired
    stream = vla.training_samples(dest, chunk_size=16)
    for mode in ("red-blue", "red-orange", "green-blue", "still"):
        name = f"layout-9250-{mode}.npz"
        with np.load(source / name) as f:
            raw = dict(f)
        with np.load(dest / "trajectories" / name) as f:
            wrist = f["rgb"][:, 1]
        for t in range(panda.STEPS):
            sample = next(stream)
            assert set(sample) == {"inputs", "action", "action_mask"}
            obs = sample["inputs"]
            assert set(obs) == {"instruction", "rgb", "q", "v", "tcp"}
            assert obs["instruction"] == panda.CHOICES[mode]
            assert list(obs["rgb"]) == ["front", "wrist"]
            np.testing.assert_array_equal(obs["rgb"]["front"], raw["rgb"][t])
            np.testing.assert_array_equal(obs["rgb"]["wrist"], wrist[t])
            for k in ("q", "v", "tcp"):
                np.testing.assert_array_equal(obs[k], raw[k][t].astype(np.float32))
            mask = sample["action_mask"]
            target = raw["action"][t : t + 16].astype(np.float32)
            np.testing.assert_array_equal(mask, np.arange(16) < len(target))
            np.testing.assert_array_equal(sample["action"][mask], target)
            assert not sample["action"][~mask].any()
    assert next(stream, None) is None
    first = next(vla.training_samples(dest, views=["wrist"]))
    assert list(first["inputs"]["rgb"]) == ["wrist"]
    assert first["action"].shape == (1, 4)
    for kwargs in [{"views": []}, {"views": ["oracle"]}, {"views": ["wrist", "wrist"]}]:
        with pytest.raises(ValueError, match="views"):
            next(vla.training_samples(dest, **kwargs))


def test_training_membership_and_aligned_sequences(paired, capsys):
    _, dest = paired
    with pytest.raises(ValueError, match="at least one"):
        vla.TrainingSet([])
    with pytest.raises(ValueError, match="Repeated"):
        vla.TrainingSet([dest, dest])
    selected = vla.TrainingSet([dest], views=["wrist", "front"])
    assert len(selected) == 4
    assert selected.summary()["training_steps"] == 368
    assert selected.summary()["sources"][0]["episodes"] == [
        "layout-9250-" + name for name in ("red-blue", "red-orange", "green-blue", "still")
    ]
    sample = next(selected.samples(chunk_size=12))
    episode = selected[0]
    assert set(episode) == {"inputs", "action"}
    obs = episode["inputs"]
    assert set(obs) == set(vla.CONTRACT["inputs"])
    assert list(obs["rgb"]) == ["wrist", "front"]
    assert obs["rgb"]["front"].shape == (panda.STEPS, 96, 96, 3)
    np.testing.assert_array_equal(episode["action"][:12], sample["action"])
    np.testing.assert_array_equal(obs["rgb"]["wrist"][0], sample["inputs"]["rgb"]["wrist"])
    for field, dim in vla.PROPRIO.items():
        assert obs[field].shape == (panda.STEPS, dim)
        np.testing.assert_array_equal(obs[field][0], sample["inputs"][field])
    assert main(["vla", "mix", str(dest), "--views", "wrist", "front"]) == 0
    assert json.loads(capsys.readouterr().out) == selected.summary()


def test_mix_rejects_held_out_overlap_and_incompatible_rigs(paired, tmp_path):
    _, dest = paired
    doc = vla.manifest(dest)
    other = tmp_path / "manifest.json"
    doc["cameras"].reverse()
    other.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="camera"):
        vla.TrainingSet([dest, tmp_path])
    with pytest.raises(ValueError, match="Repeated"):
        vla.TrainingSet([dest, tmp_path], views=["front"])
    # This set starts on what was the prior set's test layout.
    doc["cameras"].reverse()
    for n in (1, 2):
        doc["schedule"]["seed"] = 9250 + n
        shifted = {}
        for key, row in doc["episodes"].items():
            base = int(key.split("-")[1])
            new = f"layout-{base + n}"
            shifted[new + key[len("layout-9250") :]] = {
                **row,
                "case": new,
                "start": f"{base + n:064x}",
            }
        other.write_text(json.dumps({**doc, "episodes": shifted}))
        if n == 1:
            with pytest.raises(ValueError, match="Repeated"):
                vla.TrainingSet([dest, tmp_path])
    assert len(vla.TrainingSet([dest, tmp_path])) == 8
    doc["schedule"]["reserved_goal"] = None
    for row in shifted.values():
        row["split"] = row["layout_split"]
    other.write_text(json.dumps({**doc, "episodes": shifted}))
    with pytest.raises(ValueError, match="reserved"):
        vla.TrainingSet([dest, tmp_path])


def test_reject_changed_split_identity_views_and_archive(paired, tmp_path):
    _, dest = paired
    doc = vla.manifest(dest)
    file = tmp_path / "manifest.json"
    key = "layout-9250-green-orange"
    for field, value in [
        ("split", "train"),
        ("layout_split", "test"),
        ("control", True),
        ("instruction", "Keep still."),
        ("status", "failure"),
        ("view_start", "0" * 64),
    ]:
        changed = json.loads(json.dumps(doc))
        changed["episodes"][key][field] = value
        file.write_text(json.dumps(changed))
        with pytest.raises(ValueError):
            next(vla.training_samples(tmp_path))
    changed = json.loads(json.dumps(doc))
    changed["cameras"][1]["K"][0][0] += 1
    file.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="calibration"):
        vla.manifest(tmp_path)
    file.write_text(json.dumps(doc))
    (tmp_path / "trajectories").mkdir()
    (tmp_path / "trajectories/layout-9250-red-blue.npz").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        next(vla.training_samples(tmp_path))


def test_invalid_mount_before_export(paired, tmp_path):
    source, _ = paired
    with pytest.raises(ValueError, match="Unknown Panda"):
        panda_vla.export(
            source,
            tmp_path / "bad",
            views=[View("head", "object", (0, 0, 0), (1, 0, 0), (0, 0, 1), 60)],
        )
    assert not (tmp_path / "bad").exists()
    with pytest.raises(ValueError, match="unique"):
        panda_vla.export(source, tmp_path / "bad", views=[panda_views(96)[0]] * 2)
    assert not (tmp_path / "bad").exists()


def test_rehashed_changed_array_still_fails_reconstruction(tmp_path):
    (tmp_path / "evaluation").mkdir()
    data = {"camera_to_world_cv": np.eye(4)}
    sha = panda_vla._store(tmp_path, "evaluation", "trial", data, None)
    data["camera_to_world_cv"][0, 3] = 1
    with pytest.raises(ValueError, match="replay mismatch"):
        panda_vla._store(tmp_path, "evaluation", "trial", data, sha)


def test_reject_incomplete_collection_and_invalid_chunk_sizes(tmp_path):
    for n in [0, True, 1.5, panda.STEPS + 1]:
        with pytest.raises(ValueError, match="chunk"):
            next(vla.training_samples(tmp_path, chunk_size=n))
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text(
        json.dumps({"config": {"schema": panda.SCHEMA}, "episodes": {}})
    )
    with pytest.raises(ValueError, match="native Panda"):
        panda_vla.export(source, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_visibility_uses_a_pixel_threshold_and_independent_view_union():
    ids = np.array(
        [[[[10, 10, 113, 113]], [[3, 3, 115, 115]]], [[[10, 10, 3, 3]], [[115, 113, 113, 0]]]],
        np.uint16,
    )
    seen = vla._visible(ids, 10, 3, (113, 115), 2)
    np.testing.assert_array_equal(seen["package_and_destination"], [[0, 0, 1], [1, 0, 1]])
    np.testing.assert_array_equal(seen["both_fingers"], [[0, 0, 1], [0, 0, 0]])
    with pytest.raises(ValueError, match="positive"):
        vla.coverage("unused", min_pixels=0)


def test_coverage_excludes_terminal_frames_hold_controls_and_reserved_trials(paired):
    _, dest = paired
    result = vla.coverage(dest, min_pixels=1)
    assert result["training_transfer_steps"] == 3 * panda.STEPS
    assert result["views"]["wrist"]["package_and_fingers"] == 3 * panda.STEPS
    assert result["union"]["package_and_destination"] == 3 * panda.STEPS
    for view in result["views"].values():
        for k, n in view.items():
            assert 0 <= n <= result["union"][k] <= result["training_transfer_steps"]
