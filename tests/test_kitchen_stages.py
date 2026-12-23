"""Time labels follow measured events in exported action chunks."""

import json

import pytest

pytest.importorskip("roboassets")
from roboscenario.kitchen import batch, stages
from roboscenario.room_rgbd_capture import sha256


def example(activity, keys):
    events = {name: 26 + 50 * i for i, name in enumerate(keys)}
    return dict(
        steps=len(events) * 50 + 50, outcome=dict(activity=activity, events=events, passed=True)
    )


def check_partition(info):
    labels = stages.stages(info)
    assert labels[0]["stop_pair"] == 2
    for unit, n in (("tick", info["steps"]), ("pair", info["steps"] // 25)):
        assert [i for s in labels for i in range(s["start_" + unit], s["stop_" + unit])] == list(
            range(n)
        )
    return labels


def test_labels_follow_measured_meal_order():
    keys = ["handle", "opened"]
    for food in ("apple", "plum", "lime"):
        keys.extend(
            food + "_" + end for end in ("lift", "extracted", "arrived", "settled", "returned")
        )
    info = example("prepare_fruit_bowl", [*keys, "regrasp", "closed"])
    labels = check_partition(info)
    assert [s["item"] for s in labels if s["skill"] == "place"] == ["apple", "plum", "lime"]
    assert labels[-2]["skill"] == "close"
    del info["outcome"]["events"]["apple_settled"]
    with pytest.raises(ValueError, match="apple_settled"):
        stages.stages(info)


def storage_info(profile, n):
    keys = ["handle", "drawer_open"] if profile == "empty_drawer" else []
    keys.extend(
        f"trip_{i}_{end}" for i in range(1, n + 1) for end in ("lift", "turned", "above", "settled")
    )
    return dict(example(profile, keys), item="plum", items=["lime", "plum"])


def test_return_trips_and_closed_drawer():
    labels = check_partition(storage_info("organize_fridge", 4))
    assert [s["item"] for s in labels if s["skill"] == "carry"] == ["plum", "lime", "lime", "plum"]
    info = storage_info("empty_drawer", 2)
    assert check_partition(info)[1]["event"] == "drawer_open"
    info["outcome"]["passed"] = False
    with pytest.raises(ValueError, match="successful"):
        stages.stages(info)


def test_index_requires_bound_source_and_distinct_starts(tmp_path, monkeypatch):
    info = storage_info("clear_fridge", 2)
    row = dict(
        room="home_kitchen",
        task="clear_fridge_plum_left",
        seed=1,
        controller="teacher",
        item=info["item"],
        outcome=info["outcome"],
        pairs=info["steps"] // 25,
        start="same",
        split="train",
    )
    monkeypatch.setattr(stages.dataset, "eligible", lambda root: [row])
    for name in ("a", "b"):
        source = tmp_path / name / batch.name(row) / "source"
        source.mkdir(parents=True)
        data = tmp_path / (name + "-pairs")
        data.mkdir()
        (source / "trace.npz").write_bytes(b"source")
        row["sha256"] = sha256(source / "trace.npz")
        (source / "manifest.json").write_text(json.dumps(dict(info, **row, instruction="move")))
        (data / "demo.npz").write_bytes(b"episode")
        e = dict(
            row, file="demo.npz", source_sha256=row["sha256"], sha256=sha256(data / "demo.npz")
        )
        manifest = dict(
            format="roboscenario.kitchen-pairs/2", control_hz=250, observation_hz=10, episodes=[e]
        )
        (data / "manifest.json").write_text(json.dumps(manifest))
    assert stages.build(tmp_path)["demos"] == 1
    (data / "demo.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="disagrees"):
        stages.build(tmp_path)
    (data / "demo.npz").write_bytes(b"episode")
    e["split"] = "test"
    (data / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(
        stages.dataset,
        "eligible",
        lambda root: [dict(row, split="test" if root.name == "b" else "train")],
    )
    with pytest.raises(ValueError, match="Shared start"):
        stages.build(tmp_path)


def test_action_audit_detects_repeats_and_changed_commands(tmp_path):
    import numpy as np

    trace = tmp_path / "trace.npz"
    data = tmp_path / "demo.npz"
    info = dict(steps=50, joints=["a", "b"], instruction="Deliver both")
    controls = np.arange(100, dtype=float).reshape(50, 2)
    np.savez(trace, effort=controls)
    np.savez(data, action=controls.reshape(2, 25, 2), instruction=info["instruction"])
    digest = stages.audit_actions(data, trace, info)
    episode = dict(task="deliver", split="train", action_sha256=digest, file="a")
    other = dict(episode, file="b")
    assert stages.summarize([episode, other])["repeated_actions"] == [["a", "b"]]
    with pytest.raises(ValueError, match="across splits"):
        stages.summarize([episode, dict(other, split="test")])
    rows = [
        episode,
        dict(other, split="test", action_sha256="new"),
        dict(other, split="validation", action_sha256="third"),
    ]
    assert stages.summarize(rows)["commands_in_all_splits"] == 1
    controls[40, 0] = 0
    np.savez(trace, effort=controls)
    with pytest.raises(ValueError, match="Changed action"):
        stages.audit_actions(data, trace, info)
