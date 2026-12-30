"""Surface tasks need contact, ordered travel, lift-off and a stable grip."""

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.kitchen.activities import BAKING, CLEANING
from roboscenario.kitchen.surface_motion import Stroke, pattern, verify_surface


def trace(name):
    knots = pattern(name)
    points = np.array([k[:2] for k in knots])
    times = np.linspace(0, len(points) - 1, 1800)
    xy = np.array([np.interp(times, np.arange(len(points)), v) for v in points.T]).T
    p = np.column_stack((xy, np.zeros(len(xy))))
    p = np.vstack(([p[0] + [0, 0, 0.105]] * 100, p, [p[-1] + [0, 0, 0.110]] * 100))
    return p, np.ones(len(p), bool), (p[:, 2] == 0) * 0.30


@pytest.mark.parametrize(
    "job", CLEANING + tuple(j for j in BAKING if j.between), ids=lambda j: j.name
)
def test_surface_requires_contact_during_the_stroke(job):
    name = job.name
    op = Stroke(name, np.zeros(3), np.eye(3), 1)
    root, held, force = trace(name)
    result = op.measure_contact(root, held, force, 0)
    assert result and result["contact_fraction"] == 1
    force[600:640] = 0
    assert not op.measure_contact(root, held, force, 0)
    force[600:640] = 0.3
    held[1017] = False
    assert not op.measure_contact(root, held, force, 0)
    held[1017] = True
    assert not op.measure_contact(root + [0, 0, 0.004], held, force, 0)
    root[100:1900] = root[100]
    assert not op.measure_contact(root, held, force, 0)


def test_spatial_audit_rejects_wrong_board():
    root, held, force = trace("scrub_board")
    op = Stroke("scrub_board", np.zeros(3), np.eye(3), 1)
    evidence = op.measure_contact(root, held, force, 0)
    frame = np.eye(4)[:3].copy()
    board = frame.copy()
    board[2, 3] = -0.013
    replay = dict(
        task="scrub_board",
        seed=1,
        instances=[dict(name="mobile_panda", pose=frame), dict(name="cutting_board", pose=board)],
    )
    verify_surface(replay, root, evidence)
    board[0, 3] = 0.04
    with pytest.raises(ValueError, match="surface"):
        verify_surface(replay, root, evidence)
