"""Mixed-duration transfers must preserve sensor coverage for the active object."""

from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.cameras import covered, placement_ticks
from roboscenario.kitchen.procedure_jobs import WASH_SERVICE
from roboscenario.kitchen.sink_service import verify_service
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("job", WASH_SERVICE, ids=lambda j: j.name)
def test_sensor_switch_and_process_steps(job):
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
    with pytest.raises(ValueError):
        verify_service(job, landings[::-1], fixtures)
    with pytest.raises(ValueError):
        verify_service(job, landings + [0.3, 0, 0], fixtures)
