"""Each separate household goal identifies a recently observed instance."""

from types import SimpleNamespace

import pytest

pytest.importorskip("roboassets")

from roboscenario import routines, tasks
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.goals import stage_targets
from roboscenario.kitchen.outcomes import score

STAGES = [action for stages in routines.ROUTINES.values() for action, _, _ in stages]


@pytest.mark.parametrize("action", STAGES)
def test_measured_stage_uses_the_actual_instances(action):
    items = {
        "load_dishwasher": ("door", "payload", "rack"),
        "retrieve_bottle": ("door", "payload"),
        "load_microwave": ("door", "payload"),
        "unload_microwave": ("door", "payload"),
        "start_microwave": ("plus", "go"),
        "start_dishwasher": ("quick", "start"),
        "clear_two_mugs": ("short", "tall"),
    }.get(action, ("primary",))
    station = SimpleNamespace(
        item=items[0], items=items, bodies=items, load=SimpleNamespace(name="under_spout")
    )
    ticks = [250 * (i + 1) for i in range(len(tasks.task_steps(action)))]
    station.step_targets = stage_targets(action, station)
    station.score = lambda _: dict(passed=True, step_ticks=ticks)
    result = score(station, {})
    targets = result["step_targets"]
    expected = set(items)
    if action in ("fill_cup", "rinse_plate", "brew_espresso"):
        expected.add("under_spout")
        assert targets[2 if action == "brew_espresso" else 1] == "under_spout"
    assert set(targets) == expected
    assert len(targets) == len(ticks)
    ticks.pop()
    with pytest.raises(ValueError, match="measured event"):
        score(station, {})


def test_filling_checks_the_cup_and_keeps_the_control_approach_check():
    tap, cup = "sink.cold", "staged_cup"
    outcome = dict(
        passed=True, controls=[tap], step_targets=[tap, cup, tap], step_ticks=[200, 400, 600]
    )

    def frame(tick, target):
        return dict(tick=tick, sensors={"wrist": {"visible_pixels": {target: 8}}})

    frames = [frame(0, tap), frame(125, tap), frame(300, cup), frame(550, tap)]
    trial = dict(frames=frames, outcome=outcome, frames_without_coverage={tap: 1, cup: 3})
    assert covered(trial, tap, (tap,))
    for i in range(len(frames)):
        assert not covered(dict(trial, frames=frames[:i] + frames[i + 1 :]), tap, (tap,))
    assert not covered(dict(trial, frames_without_coverage={tap: 0}), tap, (tap,))
