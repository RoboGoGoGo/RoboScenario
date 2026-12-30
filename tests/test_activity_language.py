"""Episode descriptions must follow the saved task, variant, and grasp order."""

from copy import deepcopy

import pytest

from roboscenario.kitchen.activities import ACTIVITIES
from roboscenario.kitchen.activity_language import describe


def source(name, variant=0):
    a = ACTIVITIES[name]
    return {
        "task": name,
        "object": a.objects[variant],
        "task_steps": list(a.steps),
        "instruction": a.label + ".",
    }


def test_instructions_cover_all_three_variants_and_every_object():
    instructions = set()
    for name, a in ACTIVITIES.items():
        for v in range(3):
            row = source(name, v)
            original = deepcopy(row)
            text = describe(row)
            assert row == original
            assert text["instruction"].endswith(".")
            assert text["instruction"] not in instructions
            instructions.add(text["instruction"])
            assert len(text["steps"]) == len(a.steps)
            assert set(text["objects"]) == {choices[v] for choices, _, _ in a.moves}
            for label in text["objects"].values():
                assert label in text["instruction"]


def test_count_and_variant_specific_language():
    griddle = describe(source("oil_and_load_griddle", 2))
    assert "cremini mushroom" in griddle["instruction"]
    assert griddle["steps"][-2:] == ["Pick up the cremini mushroom", "Set it at the front"]
    assert "honey jar" in describe(source("serve_muffin"))["instruction"]
    assert "green lid" in describe(source("cover_steamer", 1))["instruction"]
    assert describe(source("serve_fruit_course", 0))["steps"][2] == "Pick up the salad fork"


def test_repeated_lid_grasp_uses_recorded_object_order():
    row = source("cover_steamer")
    held = ["bamboo_lid", "next_1_button_mushroom", "next_2_yellow_pepper", "bamboo_lid"]
    assert describe(dict(row, outcome={"workpieces": held})) == describe(row)
    held[1], held[2] = held[2], held[1]
    assert not describe(dict(row, outcome={"workpieces": held}))


@pytest.mark.parametrize(
    "change",
    [
        {"instruction": "Serve just the bread."},
        {"task_steps": ["Pick up the roll"]},
        {"task": "different_task"},
        {"object": "pretzel"},
        {"outcome": {"workpieces": ["brioche_roll"]}},
    ],
)
def test_preserve_custom_and_older_recordings(change):
    assert describe({**source("serve_bread"), **change}) == {}
