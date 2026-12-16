import hashlib
import json
from dataclasses import replace

import numpy as np
import pytest
from robophysics.task_config import TaskConfig
from robophysics.tasks import example

from roboscenario.__main__ import main
from roboscenario.physics import collect, replay


def test_only_robophysics_in_base_install():
    import tomllib
    from pathlib import Path

    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]
    assert [d.split(" @ ")[0] for d in project["dependencies"]] == ["robophysics"]


def test_exported_config_is_standalone(tmp_path):
    config = example("push")
    path = tmp_path / "standalone"
    metadata = collect(path, config, worlds=2, steps=2, camera_lane=1)
    assert metadata["format"] == "roboscenario.physics/2"
    assert "robogogogo" not in metadata
    assert replay(path)["environment"] == metadata["environment"]


def test_shared_scene_matches_workbench_on_every_frame(tmp_path):
    make_environment = pytest.importorskip("robogogogo.workbench.backends").make_environment
    from robogogogo.workbench.contracts import TaskConfig as WorkbenchConfig

    config = WorkbenchConfig.from_dict(example("push"))
    config = replace(config, camera_size=(40, 64), max_steps=6)
    path = tmp_path / "push"
    actions = np.full((6, 1, 1), 2.0)
    info = collect(path, config, worlds=1, actions=actions, seed=2)
    assert info["policy"] == "supplied"
    env = make_environment(config)
    try:
        obs = env.reset(2)
        assert info["environment"]["task_metadata"] == env.spec.task_metadata
        with np.load(path / "trajectory.npz", allow_pickle=False) as data:
            assert data["camera_0_depth"].shape == (7, 40, 64)
            assert data["camera_0_instance"].max() > 0
            for i in range(7):
                if i:
                    result = env.step(actions[i - 1, 0])
                    obs = result.observation
                    assert result.reward == data["reward"][i - 1, 0]
                    assert result.success == data["success"][i - 1, 0]
                np.testing.assert_array_equal(obs.state, data["state"][i, 0])
                np.testing.assert_array_equal(obs.images["side"], data["camera_0_rgb"][i])
                assert obs.timestamp == data["timestamp"][i]
    finally:
        env.close()
    assert replay(path)["steps"] == 6
    with pytest.raises(FileExistsError):
        collect(path, config)
    with (path / "trajectory.npz").open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(ValueError, match="hash"):
        replay(path)


def test_replay_recomputes_numeric_data_and_random_actions(tmp_path):
    path = tmp_path / "batch"
    cfg = example("station")
    del cfg["kwargs"]["scene"]["goal"]
    task = tmp_path / "task.json"
    task.write_text(json.dumps(cfg))
    assert (
        main(
            [
                "physics",
                "collect",
                str(path),
                "--config",
                str(task),
                "--worlds",
                "4",
                "--steps",
                "2",
                "--no-images",
            ]
        )
        == 0
    )
    assert main(["physics", "replay", str(path)]) == 0
    archive = path / "trajectory.npz"
    with np.load(archive, allow_pickle=False) as stored:
        assert set(stored.files) == {"action", "state", "timestamp", "reward"}
        arrays = dict(stored)
    assert arrays["state"].shape == (3, 4, 6)
    assert np.all(arrays["action"][:, 0] == 0)
    assert np.any(arrays["action"][:, 1] != 0)
    arrays["state"][1, 1, 0] += 1e-5
    np.savez_compressed(archive, **arrays)
    manifest = path / "manifest.json"
    doc = json.loads(manifest.read_text())
    doc["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="mismatch in state"):
        replay(path)


def test_bad_inputs_leave_no_completed_run(tmp_path):
    config = TaskConfig.from_dict(example("station"))
    for options in [
        dict(steps=0),
        dict(steps=10000),
        dict(camera_lane=2),
        dict(actions=np.zeros((2, 1))),
        dict(actions=np.full((2, 2, 1), 0.7)),
    ]:
        path = tmp_path / "bad"
        with pytest.raises(ValueError):
            collect(path, config, worlds=2, **{"steps": 2, **options})
        assert not path.exists()


@pytest.mark.parametrize("name", ["door", "drawer", "gripper"])
def test_contact_example_cli(tmp_path, name):
    out = tmp_path / name
    assert (
        main(
            [
                "physics",
                "collect",
                str(out),
                "--example",
                name,
                "--worlds",
                "2",
                "--steps",
                "3",
                "--camera-lane",
                "1",
            ]
        )
        == 0
    )
    assert replay(out)["environment"]["config"]["task"] == name


def test_collect_viewer_controls(tmp_path):
    actions = tmp_path / "actions.json"
    actions.write_text(json.dumps([[4.0]] * 4))
    out = tmp_path / "jaws"
    args = ["physics", "collect", str(out), "--example", "gripper", "--actions", str(actions)]
    with pytest.raises(SystemExit):
        main(args)
    assert not out.exists()
    assert main([*args, "--worlds", "1"]) == 0
    info = replay(out)
    assert info["steps"] == 4 and info["final_successes"] == 1
