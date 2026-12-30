"""Mixed-duration transfers must preserve sensor coverage for the active object."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks, workspace_runs
from roboscenario.kitchen.cameras import covered, placement_ticks
from roboscenario.kitchen.procedure_jobs import PARERS, WASH_SERVICE
from roboscenario.kitchen.sink_service import accessory, verify_service
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("job", WASH_SERVICE, ids=lambda j: j.name)
def test_sensor_switch_and_process_steps(job, tmp_path, monkeypatch):
    # A dry accessory gets only a lift and release. Its neighbours have
    # three extra process checkpoints on the way to the draining board.
    assert len(job.steps) == 12
    names = ("one", "two", "three")
    ticks = list(range(25, 301, 25))
    events = {}
    index = 0
    ends = []
    for i, name in enumerate(names):
        if i in job.processed:
            events["process_" + name] = dict(ticks=ticks[index + 1 : index + 4])
            index += 3
        index += 2
        ends.append(ticks[index - 1])
    outcome = dict(workpieces=list(names), step_ticks=ticks, events=events, passed=True)
    assert placement_ticks(outcome) == ends

    # Serving an existing replay should use these same release times,
    # without updating the checksummed capture on disk.
    uid = "a" * 32
    folder = tmp_path / "episodes" / uid
    folder.mkdir(parents=True)
    workspace_runs._write(folder / "replay.json", dict(outcome=outcome))
    workspace_runs._write(folder / "manifest.json", {})
    replay = workspace_runs.sha256(folder / "replay.json")
    capture = workspace_runs.sha256(folder / "manifest.json")
    monkeypatch.setattr(
        workspace_runs, "_summary", lambda _: dict(replay_sha256=replay, capture_sha256=capture)
    )
    sensors = SimpleNamespace(register=lambda _: {})
    row = workspace_runs.read(tmp_path, uid, sensors)
    assert row["workpiece_ends"] == ends
    assert workspace_runs.sha256(folder / "replay.json") == replay

    frames = []
    for t in [0, *ticks]:
        j = sum(t > e for e in ends)
        counts = {n: 10 if (t == 0 or n == names[j]) else 0 for n in names}
        frames.append(dict(tick=t, sensors={"wrist": {"visible_pixels": counts}}))
    trial = dict(frames=frames, outcome=outcome)
    assert covered(trial, "one", names)
    bad = frames[ends[0] // 25 + 1]["sensors"]["wrist"]["visible_pixels"]
    bad["two"] = 0
    assert not covered(trial, "one", names)
    bad["two"] = 10
    events["process_" + names[job.processed[0]]]["ticks"][0] += 1
    assert not covered(trial, "one", names)


@pytest.mark.parametrize("invalid", [(), (3,), (-1,), (2, 0), (1, 1)])
def test_process_index_validation(invalid):
    with pytest.raises(ValueError):
        replace(WASH_SERVICE[0], processed=invalid)


@pytest.mark.parametrize(
    "job,seed", list(zip(WASH_SERVICE, (18405, 18504, 18609, 18702, 18801), strict=True))
)
def test_only_selected_items_go_in_the_bath(job, seed):
    scene = build_station(seed, **tasks.resolve(job.name, job.objects[seed % 3], seed))
    assert scene.support == "sink"
    assert [scene.items.index(s) for s in scene.processes] == list(job.processed)
    f = scene.arm.base.root
    fixtures = {p.name: (p.root[:3, 3] - f[:3, 3]) @ f[:3, :3] for p in scene.places}
    landings = (np.array(scene.goals) - f[:3, 3]) @ f[:3, :3]
    verify_service(job, landings, fixtures)
    if job.goal == "flatware_board":
        parts = {p.name: p for p in scene.places}

        def span(name):
            return np.sort((parts[name].bounds - f[:3, 3]) @ f[:3, 1])

        napkin = span(scene.items[0])
        for board in ("wash_board", job.goal):
            lo, hi = span(board)
            assert lo < napkin[0] < napkin[1] < hi
            assert hi < span("sink")[1]
        for key in scene.items[1:]:
            assert span(key)[0] > span("sink_spout")[1] + 0.005
    with pytest.raises(ValueError):
        verify_service(job, landings[::-1], fixtures)
    with pytest.raises(ValueError):
        verify_service(job, landings + [0.3, 0, 0], fixtures)


def test_vegetable_lid_clears_swivel_spout():
    seed = 18400
    job = WASH_SERVICE[0]
    station = build_station(seed, **tasks.resolve(job.name, job.objects[seed % 3], seed))
    f = station.arm.base.root
    parts = {p.name: p for p in station.places}
    lid = parts[station.items[-1]]
    spout = parts["sink_spout"]

    def front_axis(p):
        return (p.bounds - f[:3, 3]) @ f[:3, 1]

    assert front_axis(lid).min() > front_axis(spout).max() + 0.005
    for name in station.items[:2]:
        assert front_axis(parts[name]).min() > front_axis(lid).max() + 0.005


@pytest.mark.parametrize("variant,key", list(enumerate(PARERS)))
def test_parer_grasp_balances_over_the_handle(variant, key):
    from roboassets.solids import body_frame

    shape, grip = accessory(key, variant)
    center = body_frame(shape)[0][:3, 3]
    np.testing.assert_allclose(center[:2], 0, atol=1e-6)
    # Require solid handle material under both pads, including the side
    # towards the blade. The blade must point away from the operator.
    handle = next(p for p in shape.parts if p.name == "grip")
    guard = next(p for p in shape.parts if p.name == "guard")
    assert handle.size[1] / 2 - abs(handle.center[1]) > 0.015
    assert abs(handle.center[2] - grip) < 0.002
    assert guard.center[1] + guard.size[1] / 2 < -0.020
