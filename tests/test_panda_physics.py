import numpy as np
import pytest

from roboscenario.panda_physics import STEPS, audit, layout, measure, plan, teacher


def test_paired_actions_and_split():
    cases = plan(11, 2, 3)
    assert cases == plan(11, 2, 3)
    assert {c["split"] for c in cases} == {"train", "test"}
    assert len({tuple(c["layout"]["xy"]) for c in cases}) == 5
    assert {np.sign(c["layout"]["targets"]["blue"][1]) for c in cases} == {-1, 1}
    scene = cases[0]["layout"]
    blue, orange = (teacher(scene, goal, {}, 0.36) for goal in ("blue", "orange"))
    assert blue.shape == (STEPS, 4)
    np.testing.assert_equal(blue[:38], orange[:38])
    assert np.max(abs(blue - orange)) > 0.15


def test_trajectory_alone_determines_outcome():
    scene = layout(10)
    target = [*scene["targets"]["blue"], 0.385]
    start = [*scene["xy"], 0.385]
    arrays = {
        "object": np.tile(target, (STEPS + 1, 1)),
        "q": np.zeros((STEPS + 1, 9)),
        "forces": np.zeros((STEPS + 1, 4)),
        "tcp": np.tile([0.0, 0.0, 0.46], (STEPS + 1, 1)),
        "velocity": np.zeros((STEPS + 1, 3)),
    }
    arrays["object"][0] = start
    arrays["forces"][-6:, 2] = 1.0
    assert not measure(arrays, scene, "blue", 0.36)["success"]
    arrays["object"][1:8, 2] += 0.08
    arrays["forces"][1:8, :2] = 4.0
    assert measure(arrays, scene, "blue", 0.36)["success"]
    assert not measure(arrays, scene, "orange", 0.36)["success"]
    assert not measure(arrays, scene, "still", 0.36)["success"]
    arrays["forces"][-1, 0] = 2.0
    assert not measure(arrays, scene, "blue", 0.36)["success"]


def test_rejects_split_tampering(tmp_path):
    import json

    from roboscenario.panda_physics import GOALS, SCHEMA

    cases = plan(2, 1, 1)
    cases[1]["layout"] = cases[0]["layout"]
    cfg = {
        "goals": GOALS,
        "steps": STEPS,
        "schema": SCHEMA,
        "cases": cases,
        "dt": 0.002,
        "floor": 0.36,
        "substeps": 20,
        "iterations": 24,
    }
    (tmp_path / "manifest.json").write_text(json.dumps({"config": cfg, "episodes": {}}))
    with pytest.raises(ValueError, match="schedule"):
        audit(tmp_path)
