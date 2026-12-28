"""Catalog bindings, physical outcomes, replay and negative controls."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")
from roboscenario.__main__ import main
from roboscenario.kitchen.outcomes import score
from roboscenario.kitchen.station import ITEM, REPLAY_ROOMS, ROOMS, TASKS, Station
from roboscenario.kitchen.trials import execute, replay


def test_new_recordings_only_accept_home(tmp_path):
    from roboscenario.kitchen.trials import collect

    assert ROOMS == ("home_kitchen",)
    for room in set(REPLAY_ROOMS) - set(ROOMS):
        with pytest.raises(ValueError, match="Home Kitchen"):
            collect(tmp_path / "trial", seed=7, task="lift", room=room)
        assert not (tmp_path / "trial").exists()


@pytest.mark.parametrize("room", REPLAY_ROOMS)
def test_catalog_binding_and_matching_resets(room):
    import roboassets as ra

    from roboscenario.asset_arm import mount_tree

    a = Station(17, "lift", room)
    assert a.initial == Station(17, "place", room).initial == Station(17, "hold", room).initial
    assert Station(18, "lift", room).initial != a.initial
    original = ra.place_environment(
        room, **({"robot": "preset"} if hasattr(ra, "robot_setups") else {})
    )
    assert a.arm.base.asset.name == ra.environment_info(room)["robots"][0]
    assert a.arm.base.asset.movable and len(a.model.joint_names) == 12
    assert len(a.contact_parts) == 8
    assert a.approach == pytest.approx(0.42)
    with pytest.raises(ValueError, match="fixed"):
        mount_tree(a.arm.base, a.arm.rig)
    for p, q in zip(a.places, original, strict=True):
        assert p.name == q.name and p.asset == q.asset
        if p.name not in (ITEM, a.arm.base.name):
            np.testing.assert_array_equal(p.root, q.root)


def test_lift_and_transfer_require_actual_contact_and_release():
    station = Station(7, "place")
    trace = execute(station)
    assert score(station, trace)["passed"]
    assert (np.abs(trace["effort"]) <= station.model.effort).all()
    assert not score(station, dict(trace, jaw_n=np.zeros_like(trace["jaw_n"])))["passed"]
    assert not score(station, dict(trace, support_n=np.zeros_like(trace["support_n"])))["passed"]
    assert not score(Station(7, "lift"), trace)["passed"]
    assert not score(Station(7, "hold"), trace)["passed"]


def test_controls_and_replay(tmp_path):
    path = tmp_path / "weak"
    assert main(["kitchen", "collect", str(path), "--task", "lift", "--control", "weak"]) == 0
    station, row, trace = replay(path)
    assert not row["outcome"]["passed"]
    with pytest.raises(ValueError, match="bounded"):
        execute(station, efforts=trace["effort"][:, :8])
    row["layout_sha256"] = "wrong"
    (path / "manifest.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="metadata"):
        replay(path)


def test_batch_groups_controls_and_unseen_combinations(tmp_path):
    from roboscenario.kitchen.batch import _check_groups, name, plan, run
    from roboscenario.kitchen.dataset import eligible

    spec = plan(610, 2, 1, 1)
    rows = spec["attempts"]
    assert len({name(r) for r in rows}) == len(rows)
    assert {r["room"] for r in rows if r["reserved"]} == {"home_kitchen"}
    assert {r["room"] for r in rows if r["split"] == "train"} == {"home_kitchen"}
    assert len(plan(7, 1, 0, 0)["attempts"]) == 4
    with pytest.raises(ValueError, match="same physical start"):
        _check_groups([dict(rows[0], start=x) for x in ("a", "b")])
    with pytest.raises(ValueError, match="across splits"):
        _check_groups([dict(rows[i], start="same") for i in (0, -1)])
    with pytest.raises(ValueError):
        plan(2**32 - 1, 1, 1, 1)
    (tmp_path / "plan.json").write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="changed"):
        run(tmp_path, plan(610, 1, 1, 1), 1)
    index = dict(
        errors=0,
        attempts=[dict(row, start=str(row["seed"]), outcome={"passed": True}) for row in rows],
    )
    path = tmp_path / "index.json"
    index["attempts"][0]["outcome"]["passed"] = False
    path.write_text(json.dumps(index))
    assert list(eligible(tmp_path)) == [
        r for r in index["attempts"][1:] if r["controller"] == "teacher"
    ]
    index["attempts"][-1]["split"] = "train"
    path.write_text(json.dumps(index))
    with pytest.raises(ValueError, match="disagrees"):
        list(eligible(tmp_path))


def test_learner_chunk_alignment_and_tamper_detection(tmp_path):
    from roboscenario.kitchen.dataset import episode
    from roboscenario.kitchen.trials import FORMAT
    from roboscenario.room_rgbd_capture import sha256

    raw = tmp_path / "source"
    sensors = tmp_path / "sensors"
    raw.mkdir()
    (sensors / "observations").mkdir(parents=True)
    action = np.arange(300).reshape(25, 12)
    q = np.zeros((26, 12))
    np.savez(raw / "trace.npz", effort=action, q=q, v=q, time_s=np.arange(26) / 250)
    row = dict(
        seed=5,
        task="lift",
        controller="teacher",
        item=ITEM,
        room=ROOMS[0],
        robot="mobile_panda",
        outcome={"passed": True, "events": {}},
        group="example",
        pairs=1,
        sha256=sha256(raw / "trace.npz"),
    )
    doc = dict(
        row,
        format=FORMAT,
        steps=25,
        joints=list(range(12)),
        instruction=TASKS["lift"],
    )
    (raw / "manifest.json").write_text(json.dumps(doc))
    frames = []
    for tick in (0, 25):
        file = sensors / "observations" / f"{tick}.npz"
        rgb = np.full((160, 224, 3), tick, dtype=np.uint8)
        np.savez(
            file, q=q[tick], v=q[tick], previous_action=action[:tick], front_rgb=rgb, wrist_rgb=rgb
        )
        frames.append(
            dict(tick=tick, time_s=tick / 250, observation_sha256=sha256(file), file=file.name)
        )
    trial = dict(
        doc,
        frames_without_coverage={ITEM: 0},
        frames=frames,
        start_group="example",
        control_hz=250,
        action="joint_effort",
    )
    meta = dict(trials=[trial], source_sha256=sha256(raw / "manifest.json"))
    (sensors / "manifest.json").write_text(json.dumps(meta))
    data = episode(tmp_path, row)
    np.testing.assert_array_equal(data["action"][0], action)
    assert data["front_rgb"][:, 0, 0, 0].tolist() == [0, 25]
    assert set(data) == {"front_rgb", "wrist_rgb", "q", "v", "instruction", "time_s", "action"}
    file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed kitchen frame"):
        episode(tmp_path, row)


def test_batch_export_keeps_stationary_comparisons_opt_in(tmp_path):
    from roboscenario.kitchen.batch import plan
    from roboscenario.kitchen.dataset import eligible

    spec = plan(7, 1, 0, 0)
    rows = [dict(job, start="same", outcome={"passed": True}) for job in spec["attempts"]]
    (tmp_path / "plan.json").write_text(json.dumps(spec))
    (tmp_path / "index.json").write_text(json.dumps(dict(errors=0, attempts=rows)))
    assert [r["task"] for r in eligible(tmp_path, include_holds=False)] == ["lift", "place"]
    assert [r["task"] for r in eligible(tmp_path, include_holds=True)] == ["lift", "place", "hold"]
