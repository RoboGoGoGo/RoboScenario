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


def test_home_inventory_counts_distinct_exports_and_checks_split_boundaries(tmp_path):
    import json
    from hashlib import sha256

    from roboscenario.kitchen.inventory import inventory

    row = dict(
        room="home_kitchen",
        task="stow_drawer_jar_left",
        split="train",
        start="reset",
        source_sha256="trace",
        pairs=292,
        file="demo.npz",
        sha256=sha256(b"data").hexdigest(),
    )
    root = tmp_path / "first"
    root.mkdir()
    data = root / row["file"]
    data.write_bytes(b"data")
    path = root / "manifest.json"

    def save(other):
        path.write_text(
            json.dumps(
                dict(
                    format="roboscenario.kitchen-pairs/2",
                    robot="mobile_panda",
                    episodes=[row, other, dict(row, task="hold"), dict(row, room="galley_kitchen")],
                )
            )
        )

    save(row)
    report = inventory(tmp_path, verify=True)
    assert report["demos"] == 1 and report["pairs"] == 292
    assert report["duplicates"] == 1 and report["commands"] == 1
    assert report["per_command"]["open_drawer_plum_left"] == 0
    assert report["splits"] == {"train": 1}
    save(dict(row, source_sha256="other", split="test"))
    with pytest.raises(ValueError, match="across splits"):
        inventory(tmp_path)
    save(dict(row, task="stow_drawer_jar_right"))
    with pytest.raises(ValueError, match="Conflicting"):
        inventory(tmp_path)
    save(dict(row, file="missing.npz"))
    assert inventory(tmp_path)["missing"] == [str(root / "missing.npz")]
    data.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        inventory(tmp_path, verify=True)
