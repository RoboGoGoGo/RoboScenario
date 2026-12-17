"""Drive native Panda actuators and check observations without starting a server."""

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from roboscenario import PandaScene, segment
from roboscenario.camera_rig import panda_views


def test_segment_endpoints_and_limits():
    path = segment([0, 0, 0], [1, 0, 0], steps=6, grip=4, bend=[0, 0.5, 0])
    np.testing.assert_array_equal(path[2], [0.5, 0.5, 0, 4])
    np.testing.assert_array_equal(path[-1], [1, 0, 0, 4])
    assert (np.diff(path[:, 0]) > 0).all()
    for kwargs in (dict(steps=0, grip=4), dict(steps=1, grip=21), dict(steps=2, grip=np.nan)):
        with pytest.raises(ValueError):
            segment([0, 0, 0], [1, 0, 0], **kwargs)


def test_direct_steps_are_causal_and_isolated():
    pytest.importorskip("numba")
    scene = PandaScene(seed=5104, goal="green-orange", views=panda_views(96)[1:])
    before = scene.observe()
    assert set(before) == {"instruction", "rgb", "q", "v", "tcp"}
    assert list(before["rgb"]) == ["wrist"]
    before["q"].fill(np.nan)
    before["rgb"]["wrist"].fill(0)
    assert scene.observe()["rgb"]["wrist"].any()
    pick, _ = scene.teacher_points()
    motion = segment(before["tcp"], pick, steps=12, grip=-6)
    after = scene.step(motion[0])
    scene.follow(motion[1:])
    end = scene.move_to(pick, steps=5, grip=12)
    trace = scene.trace()
    assert scene.steps == 17
    assert trace["effort"].shape == (17, 20, 9)
    np.testing.assert_array_equal(trace["action"][:12], motion)
    np.testing.assert_array_equal(trace["rgb"][1, 0], after["rgb"]["wrist"])
    np.testing.assert_array_equal(trace["q"][-1].astype("f"), end["q"])
    np.testing.assert_allclose(trace["time"], np.arange(18) / 25)
    assert np.isfinite(trace["q"]).all()
    trace["action"].fill(0)
    assert scene.trace()["action"].any()
    invalid = motion.copy()
    invalid[-1, 3] = np.inf
    for commands in (invalid, [], motion[:, :3]):
        with pytest.raises(ValueError):
            scene.follow(commands)
    assert scene.steps == 17
    with pytest.raises(ValueError, match="goal"):
        scene.reset(goal="unknown")
    assert scene.steps == 17
    scene.hold(steps=2, grip=-2)
    np.testing.assert_array_equal(scene.trace()["action"][-1], np.r_[pick, -2])
    scene.reset()
    scene.hold(steps=6)
    assert not scene.score()["success"]
    scene.reset(goal="still")
    scene.hold(steps=6)
    assert scene.score()["success"]


def test_reproduce_different_paths_and_score_weak_grasp():
    pytest.importorskip("numba")
    scene = PandaScene(seed=5103, goal="green-blue")
    first = scene.sample_path(seed=4)
    assert first.shape == (92, 4) and scene.steps == 0
    np.testing.assert_array_equal(first, scene.sample_path(4))
    second = scene.sample_path(21)
    assert not np.array_equal(first[:, :3], second[:, :3])
    scene.follow(first)
    trace = scene.trace()
    assert scene.score()["success"]
    scene.reset()
    scene.follow(second)
    assert scene.score()["success"]
    assert not np.array_equal(trace["tcp"], scene.trace()["tcp"])
    scene.reset()
    scene.follow(scene.sample_path(4, grip=0.5))
    assert not scene.score()["success"]
    scene.reset(goal="still")
    scene.follow(scene.sample_path(4))
    assert scene.score()["success"]
    np.testing.assert_array_equal(trace["rgb"][0], scene.trace()["rgb"][0])
    with pytest.raises(ValueError, match="hold"):
        scene.teacher_points()


def test_python_launcher_runs_user_script_in_callers_directory(tmp_path):
    root = Path(__file__).resolve().parents[1]
    program = tmp_path / "my_path.py"
    program.write_text(
        "from roboscenario import PandaScene\nimport sys\nprint(PandaScene.control_hz,sys.argv[1])\n"
    )
    result = subprocess.run(
        [str(root / "roboscenario"), "python", program.name, "hello"],
        cwd=tmp_path,
        env={**os.environ, "PYTHON": sys.executable},
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout.strip() == "25 hello"
