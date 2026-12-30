"""Meter water into the physical cup and follow it in the rendered scene."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboassets.solids import body_frame

from roboscenario import tasks
from roboscenario.kitchen.controls import filled_cup
from roboscenario.kitchen.station import build_station


def test_faucet_checks_the_supported_cup_and_the_surface_moves_with_it():
    seed = 3501
    key = tasks.shuffle(seed, "fill_cup")["object"]
    fill = build_station(seed, **tasks.resolve("fill_cup", key, seed))
    cup = fill.load
    fill.bodies = (cup.name,)
    frame = cup.root @ body_frame(cup.asset)[0]
    data = dict(
        contact_n=np.zeros(3),
        jaw_n=np.zeros((3, 1, 2)),
        travel=np.zeros(3),
        other_drawers=np.zeros((3, len(fill.component[0].asset.joints) - 1)),
        position=np.tile(frame[:3, 3], (3, 1, 1)),
        rotation=np.tile(frame[:3, :3], (3, 1, 1, 1)),
        support_n=np.ones((3, 1)),
    )
    data["position"][-1, 0, 0] += 0.025
    assert fill.score(data)["failure"] == "cup_outside_stream"
    data["position"][-1, 0, 0] -= 0.023
    data["support_n"][-1] = 0
    assert fill.score(data)["failure"] == "cup_outside_stream"
    fill.volume = np.array([0.0, 100.0, 100.0])
    _, _, channels = fill.render_channels(data)
    assert [joint.name for joint, _ in channels] == ["liquid_stream"]
    _, surface, _ = filled_cup(
        data, 0, cup.asset, fill.volume, name="water", radius=0.026, color=(96, 196, 239)
    )
    assert surface[0, 2] < 0
    np.testing.assert_allclose(surface[1, :2], cup.center[:2], atol=1e-9)
    assert surface[1, 2] == pytest.approx(cup.center[2] + 0.005 + 0.0001 / (np.pi * 0.026**2))
    np.testing.assert_allclose(surface[-1] - surface[1], [0.002, 0, 0], atol=1e-9)
