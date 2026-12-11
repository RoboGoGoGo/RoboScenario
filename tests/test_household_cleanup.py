import os

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1", reason="requires native robosuite runtime"
)


@pytest.fixture
def room():
    from roboscenario.household_cleanup import initialize_cleanup
    from roboscenario.household_mobile_env import make_native

    env = make_native(
        asset="toy-car",
        seed=4101,
        has_renderer=False,
        has_offscreen_renderer=False,
        use_camera_obs=False,
        control_freq=20,
        horizon=24000,
        ignore_done=True,
    )
    try:
        initialize_cleanup(env, 4101)
        yield env
    finally:
        env.close()


def test_cleanup_reseed_preserves_declared_initialization(room):
    from roboscenario.household_cleanup import initialize_cleanup

    model, data = room.sim.model._model, room.sim.data._data
    first = data.qpos.copy()
    lid = model.joint("toy-chest_joint")
    assert data.qpos[lid.qposadr[0]] == pytest.approx(lid.range[1] * 0.97)
    assert room.household.receiver == model.geom("toy_chest_floor").id
    room.step(np.zeros(12))
    initialize_cleanup(room, 4101)
    assert data.time == 0
    assert np.array_equal(data.qpos, first)
    initialize_cleanup(room, 4111)
    changed = np.flatnonzero(data.qpos != first)
    car = int(model.joint("toy-car_free").qposadr[0])
    assert set(changed) == {car, car + 1}
    assert not room.household.success


def test_measurement_target_changes_preserve_physics_and_previous_outcomes(room):
    from roboscenario.household_cleanup import CleanupController

    study = CleanupController(room)
    study.target("toy-car")
    hold = study.data.qpos[study.qids].copy()
    for _ in range(5):
        study.step(hold, -1.0)
    before = study.data.qpos.copy(), study.data.qvel.copy(), float(study.data.time)
    study.target("toy-train")
    assert np.array_equal(before[0], study.data.qpos)
    assert np.array_equal(before[1], study.data.qvel)
    assert before[2] == study.data.time
    assert set(study.meters) == {"toy-car", "toy-train"}
    assert not any(m.success for m in study.meters.values())
    assert not np.any(study.data.xfrc_applied)
    assert not np.any(study.data.qfrc_applied)


def test_chest_containment_uses_physical_wall_height_and_full_bounds(room):
    from roboscenario.household_cleanup import ChestMeasurements

    model, data = room.sim.model._model, room.sim.data._data
    meter = ChestMeasurements(room, "robot-toy")
    q = int(model.joint("robot-toy_free").qposadr[0])
    floor = meter.receiver
    # Test fixture state, not task execution evidence. Position the upright
    # robot toy inside the chest above its floor, then cross its side wall.
    data.qpos[q : q + 3] = data.geom_xpos[floor] + [0, 0, model.geom_size[floor, 2] + 0.003]
    data.qpos[q + 3 : q + 7] = [1, 0, 0, 0]
    room.sim.forward()
    sample = meter.evidence()
    assert meter.rim_height == pytest.approx(0.51)
    assert sample["inside"]
    assert sample["receiver_bounds_m"][1][2] > 0.30
    assert not meter.success  # Containment alone never earns grasp/carry credit.
    data.qpos[q] += model.geom_size[floor, 0]
    room.sim.forward()
    assert not meter.evidence()["inside"]


def test_cleanup_cli_retains_failure_and_returns_nonzero(tmp_path, monkeypatch):
    import json

    from roboscenario import household_cleanup

    def failed_start(**kwargs):
        raise RuntimeError("Deliberate native startup failure")

    monkeypatch.setattr(household_cleanup, "make_native", failed_start)
    output = tmp_path / "failed-study"
    assert household_cleanup.main(["--output", str(output), "--limit", "1"]) == 1
    summary = json.loads((output / "summary.json").read_text())
    assert not summary["passed"] and not summary["source_changed"]
    assert "Deliberate native startup failure" in summary["error"]
    assert summary["steps"] == 0
    assert (output / "sources/textures/linen-weave.png").is_file()
    assert json.loads((output / "trace.json").read_text()) == []
