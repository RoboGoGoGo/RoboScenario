"""A rinse needs actual wet strokes and time draining over the sink."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario import tasks
from roboscenario.kitchen.station import build_station
from roboscenario.kitchen.washing import RINSE_HEIGHT, Rinse, verify_dip


def stroke(side):
    origin = np.array([0, -0.04, RINSE_HEIGHT])
    op = Rinse(origin, np.array([1, 0, 0]), 0.020, side)
    previous = origin + [0.22, 0, 0.10]
    path = []
    for node, t in op.route():
        path.append(np.linspace(previous, node, t))
        previous = node
    return op, np.vstack(path)


@pytest.mark.parametrize("side", (-1, 1))
def test_bath_evidence(side):
    op, path = stroke(side)
    held = np.ones(len(path), dtype=bool)
    doc = {"instances": [{"name": "sink", "pose": np.eye(4)[:3]}]}
    result = op.measure(path, held, 0)
    first, last, drain = result["ticks"]
    assert first < result["turn_tick"] < last < drain
    assert result["stroke_m"] > 0.06
    assert result["duration_s"] > 1.2
    verify_dip(doc, path, result)
    # A direct carry, a broken grasp, no drain or an excursion out of
    # the liquid invalidate a seemingly successful final placement.
    altered = path.copy()
    altered[:, 2] += 0.1
    assert op.measure(altered, held, 0) is None
    altered = path.copy()
    altered[:, 0] = 0
    assert op.measure(altered, held, 0) is None
    altered = path.copy()
    altered[last, 2] = RINSE_HEIGHT + 0.02
    assert op.measure(altered, held, 0) is None
    with pytest.raises(ValueError, match="exposure"):
        verify_dip(doc, altered, result)
    assert op.measure(path[: drain - 1], held[: drain - 1], 0) is None
    held[result["turn_tick"]] = False
    assert op.measure(path, held, 0) is None


def test_real_sink():
    task = "wash_citrus"
    seed = 11601
    station = build_station(seed, **tasks.resolve(task, tasks.shuffle(seed, task)["object"], seed))
    assert station.support == "sink"
    assert set(station.processes) == set(station.items)
    sink = next(p for p in station.places if p.name == "sink")
    water = next(p for p in sink.asset.parts if p.name == "water_surface")
    assert not water.collision
    surface = water.center[2] + water.half[2]
    assert surface == pytest.approx(RINSE_HEIGHT)
    assert station.steps % 25 == 0
    assert len(tasks.task_steps(task)) == 5
    assert len(tasks.task_steps("wash_snack_pair")) == 10
