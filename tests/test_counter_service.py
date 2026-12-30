"""Transfers require independent support, a stable grasp and undisturbed neighbors."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen import trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "action,seed",
    [
        ("stack_plates", 4001),
        ("nest_bowls", 4100),
        ("select_apple", 4201),
        ("basket_tomatoes", 4300),
        # The far pick on this L-shaped run passes beneath a wall cabinet.
        ("basket_tomatoes", 34507),
        ("set_place", 4400),
        ("unstack_plates", 4700),
        ("separate_bowls", 4800),
        ("rest_spoon", 4905),
        ("sort_produce", 5004),
        ("serve_coffee", 5104),
    ],
)
def test_counter_service(action, seed):
    key = tasks.shuffle(seed, action)["object"]
    station = build_station(seed, **tasks.resolve(action, key, seed))
    d = trials.execute(station)
    r = station.score(d)
    assert r["passed"], r
    assert len(r["step_ticks"]) == len(tasks.task_steps(action))
    assert np.all(np.diff(r["step_ticks"]) > 0)
    assert station.torso_locked
    assert len(set(p.name for p in station.places)) == len(station.places)
    if action in {"sort_produce", "serve_coffee"}:
        assert len(r["step_ticks"]) == 4
        assert r["step_ticks"][1] < r["events"]["grasp_" + station.items[1]]
        edited = d["position"].copy()
        edited[-1, 1] = edited[-1, 0]
        assert not station.score({**d, "position": edited})["passed"]
    for i, name in enumerate(station.items):
        edited = d["jaw_n"].copy()
        edited[:, i] = 0
        assert not station.score({**d, "jaw_n": edited})["passed"], name
    if action in {"select_apple", "rest_spoon"}:
        edited = d["position"].copy()
        edited[-1, 1, 0] += 0.01
        assert not station.score({**d, "position": edited})["passed"]
    if action != "select_apple":
        edited = d["support_n"].copy()
        edited[-1, 0] = 0
        assert not station.score({**d, "support_n": edited})["passed"]


@pytest.mark.parametrize("steps", [2, 3])
def test_visibility_follows_current_object_through_release(steps):
    names = ("first", "second", "third")
    ticks = list(range(1, 3 * steps + 1))
    frames = []
    for t in range(ticks[-1] + 2):
        active = min((t - 1) // steps, 2)
        pixels = {name: 8 if t == 0 or i == active else 0 for i, name in enumerate(names)}
        frames.append(dict(tick=t, sensors={"wrist": dict(visible_pixels=pixels)}))
    trial = dict(frames=frames, outcome=dict(passed=True, workpieces=names, step_ticks=ticks))
    assert covered(trial, names[0], names)
    for tick, name in [(0, "third"), (steps, "first"), (steps + 1, "second"), (-1, "third")]:
        pixels = frames[tick]["sensors"]["wrist"]["visible_pixels"]
        pixels[name] = 7
        assert not covered(trial, names[0], names)
        pixels[name] = 8
