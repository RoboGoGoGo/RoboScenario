"""The spoken cue, sampled workpiece, contact scoring and replay describe the same tomato."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")

import roboassets as ra

from roboscenario import tasks
from roboscenario.kitchen import ingredients, trials
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.station import build_station

ACTION = "select_tomato"


def test_no_ambiguous_descriptions_or_fixed_pick_position():
    target = tasks._task(ACTION).targets[0]
    seen, positions = set(), set()
    for seed in range(60):
        group = ingredients.selection(ACTION, target, seed, None)
        cue = [ingredients.tomato_description(r["color"], r["shape"]) for r in group.values()]
        assert len(set(cue)) == len(group) == 3
        assert all(r["food"] == "tomato" and r["state"] == "whole" for r in group.values())
        seen.add(group[target.asset]["key"])
        layout = ingredients.tomato_positions(seed)
        assert layout.keys() == group.keys()
        positions.add(list(layout).index(target.asset))
        points = np.asarray(list(layout.values()))
        assert np.all(np.diff(points[:, 0]) > 0.12)
    assert seen == {s.key for s in ingredients.target_specimens(ACTION, target.asset)}
    assert positions == {0, 1, 2}


def test_pinning_one_tomato_keeps_the_kitchen_and_slots():
    seed = 57004
    original = tasks.resolve(ACTION, "tomato", seed)
    alternate = tasks.resolve(ACTION, "tomato", seed, specimen="fluted")
    assert original["design"]["recipe"] == alternate["design"]["recipe"]
    changes = json.loads(json.dumps(alternate["design"]))
    assert tasks.resolve(ACTION, "tomato", seed, **ingredients.overrides(changes)) == alternate
    assert changes["ingredients"]["salad_tomato"]["key"] == "fluted"
    for key in ("cherry", "beefsteak", "persian"):
        with pytest.raises(ValueError, match="incompatible"):
            tasks.resolve(ACTION, "tomato", seed, specimen=key)


@pytest.mark.parametrize("seed", [57003, 57004, 57031])
def test_selected_tomato_matches_all_three_native_meshes_and_motions(seed):
    spec = tasks.resolve(ACTION, "tomato", seed)
    selected = spec["design"]["ingredients"]
    station = build_station(seed, **spec)
    assert station.hold and station.torso_locked and station.items == (station.item,)
    assert set(station.bodies) == set(selected) and len(station.distractors) == 2
    placed = {p.name: p for p in station.places}
    for name, info in selected.items():
        cue = ingredients.tomato_description(info["color"], info["shape"])
        assert (cue in station.instruction) == (name == station.item)
        assert placed[name].asset == ra.specimen_info(info["key"]).build(as_name="salad_tomato")
    data = trials.execute(station)
    outcome = station.score(data)
    assert outcome["passed"], outcome
    assert np.linalg.norm(data["position"][-1, 0, :2] - data["position"][0, 0, :2]) < 0.005
    assert set(outcome["candidates"]) == set(station.bodies)
    assert len(outcome["step_ticks"]) == len(tasks.task_steps(ACTION)) == 2
    for i in (1, 2):
        moved = data["position"].copy()
        moved[len(moved) // 2, i, 0] += 0.01
        wrong = station.score({**data, "position": moved})
        assert wrong["failure"] == "disturbed_" + station.bodies[i]
    # Only the requested tomato has a jaw channel. A single pad is insufficient.
    jaw = data["jaw_n"].copy()
    jaw[:, 0, 1] = 0
    assert not station.score({**data, "jaw_n": jaw})["passed"]


def test_a_late_or_wrist_only_view_does_not_disambiguate_the_first_frame():
    names = ["a", "target", "b"]
    pixels = dict.fromkeys(names, 42)
    wrist = dict.fromkeys(names, 58)
    trial = {
        "outcome": {"passed": True, "candidates": names, "workpieces": ["target"]},
        "frames_without_coverage": dict.fromkeys(names, 0),
        "frames": [
            {
                "sensors": {
                    "onboard": {"visible_pixels": pixels},
                    "wrist": {"visible_pixels": wrist},
                }
            },
            {"sensors": {"onboard": {"visible_pixels": wrist}}},
        ],
    }
    assert covered(trial, "target", ("target",))
    for malformed in ([], None, names + ["a"], ["target", "a", "a"], ["target", "a", {}]):
        trial["outcome"]["candidates"] = malformed
        assert not covered(trial, "target", ("target",))
    trial["outcome"]["candidates"] = names
    pixels["b"] = 2
    assert not covered(trial, "target", ("target",))
    del pixels["b"]
    assert not covered(trial, "target", ("target",))


def test_review_ranks_the_least_visible_choice_through_contact_and_hold(monkeypatch):
    from types import SimpleNamespace

    rg = pytest.importorskip("robographics")
    from roboscenario.kitchen import review

    group = ["a", "picked", "b"]
    trial = {
        "instances": {name + ".body": i + 1 for i, name in enumerate(group)},
        "outcome": {"step_ticks": [600, 1200], "candidates": group},
    }
    room = review._lens(np.eye(4), (0.36, 0.05, 1.35), (0, -0.52, 1.02), 50)
    visited = set()
    clear = True

    def render(world, camera, *, transforms):
        visited.add(transforms)
        labels = np.zeros((180, 320), dtype=np.uint32)
        x = camera.eye[0]
        # The room side has larger masks. On the opposite side the best
        # reset view loses a neighbor to the forearm during the grasp.
        count = (
            200 if x > 0 else 150 if np.isclose(x, -0.36) else 80 if np.isclose(x, -0.25) else 40
        )
        labels[:3, :count] = [[1], [2], [3]]
        if not clear or (np.isclose(x, -0.36) and transforms == 600):
            labels[2] = 0
        return SimpleNamespace(depth=np.ones_like(labels), instance=labels)

    monkeypatch.setattr(review, "pose_at", lambda data, tick: tick)
    monkeypatch.setattr(rg, "Renderer", lambda *a, **kw: SimpleNamespace(render_worlds=render))
    args = np.eye(4), None, None, trial, room
    lens = review._choice_front(*args)
    assert visited == {0, 300, 600, 800, 1200}
    np.testing.assert_allclose(np.asarray(lens["camera_to_world_cv"])[:3, 3], [-0.25, -0.1, 1.42])
    clear = False
    with pytest.raises(ValueError, match="No clear front"):
        review._choice_front(*args)
