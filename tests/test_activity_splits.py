"""Evaluation indices refer to the original export and never modify the LeRobot split."""

import json
from collections import Counter
from random import Random

import pytest

from roboscenario.kitchen.activity_splits import build, main


def trio(task, layouts):
    return [
        dict(
            frames=10 + task,
            source=dict(
                task=f"task_{task}",
                scene=f"room_{n}",
                start_group=f"start_{task}_{n}",
                trial=f"trial_{task}_{n}",
            ),
        )
        for n in layouts
    ]


def indexed(episodes):
    return [dict(ep, episode_index=i) for i, ep in enumerate(episodes)]


def test_three_balanced_folds_independent_of_file_order():
    rng = Random(29)
    rows = [r for i in range(100) for r in trio(i, rng.sample(range(30), 3))]
    rng.shuffle(rows)
    result = build(indexed(rows))
    reverse = build(indexed(rows[::-1]))
    assert result["episode_order"] == [r["source"]["trial"] for r in rows]
    layouts = []
    held_out = []
    for k, split in enumerate(result["splits"]):
        assert split["fold"] == k
        train, test = split["training_episode_indices"], split["evaluation_episode_indices"]
        assert sorted(train + test) == list(range(300))
        assert set(Counter(rows[i]["source"]["task"] for i in test).values()) == {1}
        assert set(Counter(rows[i]["source"]["task"] for i in train).values()) == {2}
        assert test == [
            299 - i for i in reversed(reverse["splits"][k]["evaluation_episode_indices"])
        ]
        assert (
            split["training_intervals"]
            == split["evaluation_intervals"] * 2
            == sum(range(10, 110)) * 2
        )
        layouts.append(Counter(rows[i]["source"]["scene"] for i in test))
        held_out.extend(test)
    assert sorted(held_out) == list(range(300))
    for name in {r["source"]["scene"] for r in rows}:
        counts = [g[name] for g in layouts]
        assert max(counts) - min(counts) <= 1


def test_hold_out_whole_layout():
    rows = indexed(trio(1, [1, 2, 3]) + trio(2, [1, 3, 4]))
    result = build(rows, by="layout")
    assert len(result["splits"]) == 4
    for s in result["splits"]:
        for group in ("training", "evaluation"):
            ids = s[f"{group}_episode_indices"]
            assert s[f"{group}_intervals"] == sum(rows[i]["frames"] for i in ids)
            assert all(
                (rows[i]["source"]["scene"] == s["held_out_layout"]) == (group == "evaluation")
                for i in ids
            )


@pytest.mark.parametrize("field", ["trial", "scene", "start_group"])
def test_reject_duplicates(field):
    rows = indexed(trio(1, [1, 2, 3]))
    rows[1]["source"][field] = rows[0]["source"][field]
    with pytest.raises(ValueError):
        build(rows)


def test_reject_incomplete_trios_and_reordered_metadata():
    rows = indexed(trio(1, [1, 2, 3]))
    for bad in ([], rows[:2], rows[::-1]):
        with pytest.raises(ValueError):
            build(bad)


def test_writes_only_a_new_index(tmp_path):
    meta = tmp_path / "meta"
    meta.mkdir()
    rows = indexed(trio(1, [1, 2, 3]))
    info = dict(total_episodes=3, total_frames=33, codebase_version="v3.0")
    (meta / "info.json").write_text(json.dumps(info))
    (meta / "roboscenario.json").write_text(json.dumps(dict(episodes=rows)))
    path = tmp_path / "folds.json"
    argv = [str(tmp_path), "--by", "layout", "--output", str(path)]
    main(argv)
    with pytest.raises(SystemExit):
        main(argv)
    assert json.loads(path.read_text()) == build(rows, "layout")
    info["total_frames"] = 32
    (meta / "info.json").write_text(json.dumps(info))
    other = tmp_path / "wrong.json"
    with pytest.raises(SystemExit):
        main(argv[:-1] + [str(other)])
    assert not other.exists()
