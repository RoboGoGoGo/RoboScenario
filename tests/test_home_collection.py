"""Reserve full Home kitchen starts across matched instructions."""

import pytest

pytest.importorskip("roboassets")
from roboscenario.kitchen.batch import _check_groups, plan, validate_plan


@pytest.mark.parametrize(
    "args",
    [
        dict(ingredients=["egg", "tomato"]),
        dict(ingredients=["jar", "tin"], stacked=True),
        dict(refrigerated=True, shelf="fruit"),
        dict(ingredients=["tin", "jar"], shuttle=True),
        dict(paired=True),
    ],
)
def test_reserve_home_starts(args):
    doc = plan(4100, 8, 1, 1, home_only=True, **args)
    validate_plan(doc)
    for row in doc["attempts"]:
        assert row["room"] == "home_kitchen"
        assert row["split"] == (
            "train" if row["seed"] < 4108 else "validation" if row["seed"] == 4108 else "test"
        )
        assert row["reserved"] == (row["split"] == "test")
    with pytest.raises(ValueError):
        validate_plan(dict(doc, home_only=False))
    legacy = plan(10, 1, 1, 1)
    assert [r["room"] for r in legacy["attempts"][::4]] == [
        "home_kitchen",
        "galley_kitchen",
        "corner_kitchen",
    ]


def test_disallow_shared_physical_start():
    rows = [
        dict(room="home_kitchen", seed=i, split=kind, start="same")
        for i, kind in enumerate(("train", "test"))
    ]
    with pytest.raises(ValueError, match="across splits"):
        _check_groups(rows)
