"""The second cooking operation needs its own tool, path and timestamps."""

from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.cookware import FILL
from roboscenario.kitchen.hob_motion import HobMotion, pattern, verify_hob
from roboscenario.kitchen.range_jobs import STOVETOP
from roboscenario.kitchen.range_service import pot_cover, verify_cooking
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize("job", STOVETOP[2:])
def test_second_tool_is_measured_from_its_own_lift(job):
    with pytest.raises(ValueError):
        replace(job, processed=(0,))
    op = HobMotion(job.second, np.zeros(3), np.eye(3), FILL[job.technique][1], 1)
    nodes = list(op.route())
    knots = pattern(job.second)
    parts = []
    for i, ((a, _), (b, n)) in enumerate(zip(nodes, nodes[1:])):
        t = (n or 75) if len(knots) < 20 or i == 0 or i >= len(knots) else 46
        parts.append(np.linspace(a, b, t, endpoint=False))
    tip = np.vstack(parts)
    evidence = op.measure(tip, np.ones(len(tip), bool), 0)
    assert evidence
    replay = dict(
        seed=1,
        task=job.name,
        step_ticks=[0],
        instances=[dict(name="cooking_vessel", pose=np.eye(4)[:3])],
    )
    verify_hob(replay, tip, evidence, visit=1, start=0)
    with pytest.raises(ValueError):
        verify_hob(replay, tip, evidence, visit=1, start=evidence["ticks"][-1])


@pytest.mark.parametrize("job,seed", list(zip(STOVETOP, (18900, 19005, 19110, 19203), strict=True)))
def test_service_at_existing_front_burner(job, seed):
    s = build_station(seed, **tasks.resolve(job.name, job.objects[seed % 3], seed))
    assert s.support == "oven"
    assert len(s.processes) == len(job.processed)
    assert len(job.steps) == 2 * len(job.moves) + 3 * len(s.processes)
    assert [op.name for op in s.processes.values()] == [job.technique] + (
        [job.second] if job.second else []
    )
    f = s.arm.base.root
    fixtures = {p.name: (p.root[:3, 3] - f[:3, 3]) @ f[:3, :3] for p in s.places}
    targets = (np.array(s.goals) - f[:3, 3]) @ f[:3, :3]
    verify_cooking(job, targets, fixtures)
    for i in range(len(targets)):
        wrong = targets.copy()
        wrong[i, 1] += 0.056
        with pytest.raises(ValueError):
            verify_cooking(job, wrong, fixtures)


@pytest.mark.parametrize("variant", range(3))
def test_lid_grip_clearance(variant):
    model, height = pot_cover(variant)
    knob = next(p for p in model.parts if p.name == "knob")
    rim, *neck = model.radial.sections
    assert rim[1] > 0.11
    assert neck[0][0] < height < neck[-1][0]
    for _, radius, _ in neck:
        assert abs(radius - knob.size[0]) <= 0.0011
        assert 0.04 - radius > 0.010
