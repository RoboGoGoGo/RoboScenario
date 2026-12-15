import numpy as np
import pytest

from roboscenario.panda_mug import GRASPS, commands, plan, score
from roboscenario.panda_trials import record


def test_matched_controls_and_reserved_layouts():
    cases = list(plan(12000, 1, 2))
    assert cases == list(plan(12000, 1, 2))
    assert len({c["seed"] for c in cases}) == 9
    for name in GRASPS:
        assert [c["split"] for c in cases if c["mesh"] == name] == ["train", "test", "test"]
    point = np.array([0.32, -0.04, 0.46])
    rim = commands(point, point, "rim")
    weak = commands(point, point, "weak")
    np.testing.assert_array_equal(weak[:, :3], rim[:, :3])
    assert rim[:, 3].max() > weak[:, 3].max()
    assert commands(point, point, "hold").shape == (92, 4)


def test_no_credit_for_sliding_tipping_or_retained_grasp():
    trace = {k: np.zeros((93, 3)) for k in ("tcp", "object", "velocity", "q")}
    trace["rotation"] = np.tile(np.eye(3), (93, 1, 1))
    trace["forces"] = np.zeros((93, 4))
    assert score(trace, "hold")["success"]
    trace["object"][57:, 1] = 0.09
    assert not score(trace, "rim")["success"]
    trace["object"][42:58, 2] = 0.06
    trace["forces"][42:58, :2] = 10.0
    trace["tcp"][-1, 2] = 0.12
    assert score(trace, "rim")["success"]
    trace["forces"][-2, 0] = 5
    assert not score(trace, "rim")["success"]
    trace["forces"][-2, 0] = 0.0
    trace["rotation"][50] = np.diag([-1.0, 1.0, -1.0])
    assert not score(trace, "rim")["success"]


def test_archive_replay_detects_altered_frame(tmp_path):
    path = tmp_path / "sample.npz"
    trace = {k: np.zeros((2, 3)) for k in ("q", "rgb", "depth", "instance")}
    args = ({"q": None}, trace, {"split": "test"}, "Keep still.", False, {"success": True}, path)
    expected = record(*args, None)
    assert expected == record(*args, expected)
    trace["rgb"][-1, 0] = 1
    with pytest.raises(AssertionError):
        record(*args, expected)
