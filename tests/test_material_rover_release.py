"""Reject stale or mismatched native controller/browser evidence before launch."""

import json

import pytest

from roboscenario import material_rover_release as gate


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    for name in gate.SOURCES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    release_path = tmp_path / "release.json"
    monkeypatch.setattr(gate, "RELEASE", release_path)
    hashes = gate.implementation_hashes()
    native = {
        name: hashes["src/roboscenario/" + name]
        for name in (
            "material_rover_scene.py",
            "material_rover_control.py",
            "material_robot_ik.py",
            "material_collision_geometry.py",
        )
    }
    receipts = {
        "model": dict(composed_native_sha256="native"),
        "controls": dict(source_sha256=native),
        "drive": dict(scene_sha256="room", source_sha256=native),
        "geometry": dict(room_scene_sha256="room"),
        "browser": dict(
            implementation_sha256=hashes,
            current_scene_identity=dict(sha256="room"),
            native_model_sha256="native",
        ),
    }
    evidence = {}
    for name, receipt in receipts.items():
        receipt.update(passed=True, recording=False)
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(receipt))
        evidence[name] = dict(path=path.name, sha256=gate.digest(path))
    robot = tmp_path / "runs/material-robots/rover-v1/manifest.json"
    robot.parent.mkdir(parents=True)
    robot.write_text("{}")
    parent = (
        gate.Path(gate.__file__).with_name("assets") / "room_detail/bedroom-material-current.json"
    )
    release = dict(
        schema="roboscenario-bedroom-rover-release-v1",
        native_backend="mujoco-4.1.0",
        implementation_sha256=hashes,
        robot_grasp_qualified=False,
        recording=False,
        generated_episodes=0,
        scene_sha256="room",
        native_model_sha256="native",
        parent_release_sha256=gate.digest(parent),
        robot_source_manifest_sha256=gate.digest(robot),
        evidence=evidence,
    )
    release_path.write_text(json.dumps(release))
    return tmp_path, release_path, release


def test_source_drift_disables_entry_instead_of_launching_an_old_controller(candidate):
    root, _, _ = candidate
    assert gate.verify("room") and gate.available("room")
    (root / gate.SOURCES[0]).write_text("changed")
    assert not gate.available("room")
    with pytest.raises(ValueError, match="implementation"):
        gate.verify("room")


def test_room_mismatch_and_missing_evidence_fail_closed(candidate):
    root, path, release = candidate
    assert not gate.available("other-room")
    (root / "controls.json").unlink()
    assert not gate.available("room")
    del release["evidence"]["controls"]
    path.write_text(json.dumps(release))
    with pytest.raises(ValueError, match="five"):
        gate.verify("room")


def test_matching_receipt_hash_does_not_qualify_a_different_native_model(candidate):
    root, path, release = candidate
    browser = root / "browser.json"
    value = json.loads(browser.read_text())
    value["native_model_sha256"] = "other-model"
    browser.write_text(json.dumps(value))
    release["evidence"]["browser"]["sha256"] = gate.digest(browser)
    path.write_text(json.dumps(release))
    assert not gate.available("room")
    with pytest.raises(ValueError, match="native model"):
        gate.verify("room")


def test_matching_receipt_hash_does_not_qualify_stale_controller_source(candidate):
    root, path, release = candidate
    receipt = root / "controls.json"
    value = json.loads(receipt.read_text())
    value["source_sha256"]["material_robot_ik.py"] = "old"
    receipt.write_text(json.dumps(value))
    release["evidence"]["controls"]["sha256"] = gate.digest(receipt)
    path.write_text(json.dumps(release))
    with pytest.raises(ValueError, match="predate"):
        gate.verify("room")
