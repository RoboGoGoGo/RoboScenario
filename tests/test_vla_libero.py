"""Exercise shared VLA views and action chunks without distributing LIBERO assets."""

import json
from hashlib import sha256

import numpy as np
import pytest

from roboscenario import (
    panda_drawer,
    panda_mug,
    panda_physics,
    panda_rollout,
    panda_vla,
    vla,
    vla_libero,
)
from roboscenario.vla_review import review


def test_distinct_mug_layouts_and_controls():
    schedule = {
        "task": "mug",
        "seed": 12400,
        "layouts": {"train": 3, "development": 0, "test": 3},
        "reserved_goal": None,
    }
    records = {}
    for case in vla_libero.cases(schedule):
        start = sha256(str(case["seed"]).encode()).hexdigest()
        for key, identity in vla_libero.attempts("mug", case).items():
            # Even a control that happens to succeed must stay out of training.
            records[key] = {
                **identity,
                "status": "success",
                "measurements": {"success": True},
                "sha256": start,
                "trajectory_sha256": start,
                "evaluation_sha256": start,
                "view_start": start,
                "start": start,
            }
    doc = {"schedule": schedule, "episodes": records}
    vla._check_schedule(doc)
    train = [row for row in records.values() if vla._eligible(row)]
    assert len(train) == 6
    assert {row["goal"] for row in train} == {"rim", "hold"}
    assert {row["mesh"] for row in train} == set(panda_mug.GRASPS)
    for key, field, value in [
        ("12400-handle", "control", False),
        ("12400-weak", "goal", "rim"),
        ("12401-rim", "mesh", "porcelain_mug"),
        ("12404-hold", "split", "train"),
        ("12404-hold", "instruction", panda_mug.MOVE),
    ]:
        bad = {**records, key: {**records[key], field: value}}
        with pytest.raises(ValueError, match="identity"):
            vla._check_schedule({**doc, "episodes": bad})
    with pytest.raises(ValueError, match="every mug"):
        list(vla_libero.cases({**schedule, "layouts": {**schedule["layouts"], "test": 2}}))
    with pytest.raises(ValueError, match="Incomplete"):
        vla._check_schedule({**doc, "episodes": {**records, "extra": records["12400-hold"]}})


def test_check_mug_source_before_creating_an_export(tmp_path):
    cfg = {
        "schema": "roboscenario.panda-mug.v1",
        "assets": {},
        "learner_inputs": ["rgb", "q", "v", "tcp", "instruction"],
        "teacher_inputs": vla_libero.TEACHER["mug"],
        "physics_hz": 500,
        "camera": panda_physics.camera_settings(96),
        "cases": list(panda_mug.plan(12400, 1, 1)),
    }
    episodes = {
        f"{c['seed']}-{mode}": {"status": "success"}
        for c in cfg["cases"]
        for mode in panda_mug.COMMANDS
    }
    source = {"config": cfg, "episodes": episodes}
    for name in panda_mug.GRASPS:
        folder = tmp_path / name
        folder.mkdir()
        path = folder / (name + "_col.obj")
        path.write_text(name)
        cfg["assets"][name] = sha256(path.read_bytes()).hexdigest()
    schedule, _, planned = vla_libero.prepare(source, tmp_path)
    assert len(planned) == 24
    assert schedule["layouts"] == {"train": 3, "test": 3, "development": 0}
    cfg["learner_inputs"].append("depth")
    assert "depth" not in vla._contract(schedule)["inputs"]
    assert vla_libero.prepare(source, tmp_path)[0] == schedule
    cfg["cases"][1]["mass"] += 0.01
    with pytest.raises(ValueError, match="schedule"):
        vla_libero.prepare(source, tmp_path)
    cfg["cases"] = list(panda_mug.plan(12400, 1, 1))
    episodes["12400-weak"]["status"] = "error"
    with pytest.raises(ValueError, match="errored"):
        vla_libero.prepare(source, tmp_path)
    path.write_text("different mesh")
    with pytest.raises(ValueError, match="differs"):
        vla_libero.prepare(source, tmp_path)


def test_replay_drawer_uses_recorded_fixture_position_and_excludes_controls(tmp_path):
    pytest.importorskip("numba")
    # Independent test slider. Its measured outcome can differ from the LIBERO cabinet.
    xml = tmp_path / "slider.xml"
    xml.write_text(
        '<mujoco><worldbody><body pos="0 -0.05 0.17">'
        '<joint name="top_level" type="slide" axis="0 1 0" range="-0.15 0" damping="2"/>'
        '<geom type="box" size="0.075 0.012 0.045" mass="0.4"/>'
        "</body></worldbody></mujoco>"
    )
    source, dest = tmp_path / "source", tmp_path / "vla" / "drawer"
    assert panda_drawer.main([str(xml), str(source), "--train", "1", "--test", "1"]) == 0
    with pytest.raises(ValueError, match="--asset"):
        panda_vla.export(source, dest)
    assert not dest.exists()
    result = panda_vla.export(source, dest, asset=xml)
    assert result == panda_vla.audit(source, dest, asset=xml)
    assert result["episodes"] == 6
    assert review(tmp_path, "/api/vla/drawer")["task"] == "drawer"
    doc = vla.manifest(dest)
    assert doc["contract"]["teacher"] == ["fixture origin", "initial tcp"]
    train = {k for k, r in doc["episodes"].items() if vla._eligible(r)}
    assert "11000-hold" in train and train <= {"11000-hold", "11000-close"}
    assert len(list(vla.training_samples(dest, chunk_size=8))) == 92 * len(train)
    report = vla.coverage(dest)
    assert report["training_drawer_steps"] == 92 * ("11000-close" in train)
    assert "destination" not in report["union"]
    for mode in ("close", "hold", "overtravel"):
        key = "11000-" + mode
        with (
            np.load(source / (key + ".npz")) as raw,
            np.load(dest / "evaluation" / (key + ".npz")) as aux,
        ):
            np.testing.assert_array_equal(aux["instance"][:, 0], raw["instance"])
            assert np.any(aux["instance"][:, 0] == 200)
        page = review(tmp_path, "/api/vla/drawer/" + key)
        assert len(page["images"]) == 93 and len(page["images"][0]) == 2
    run = tmp_path / "hold"
    result = panda_rollout.evaluate(
        source, dest, run, asset=xml, name="Hold", factory=lambda: lambda obs: np.r_[obs["tcp"], 0]
    )
    assert result["episodes"] == 2 and result["groups"]["hold"]["success"] == 1
    assert result["groups"]["movement"]["failure"] == 1
    assert panda_rollout.replay(source, dest, run, asset=xml) == result
    original = xml.read_bytes()
    xml.write_bytes(original + b"\n")
    with pytest.raises(ValueError, match="differs"):
        panda_vla.audit(source, dest, asset=xml)
    xml.write_bytes(original)
    file = source / "manifest.json"
    metadata = json.loads(file.read_text())
    metadata["episodes"]["11000-close"]["metrics"]["travel_m"] += 0.01
    file.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="changed LIBERO trial outcome"):
        panda_vla.export(source, tmp_path / "changed", asset=xml)
    assert not (tmp_path / "changed" / "manifest.json").exists()
