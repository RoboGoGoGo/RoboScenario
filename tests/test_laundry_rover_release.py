import json

import pytest

from roboscenario import laundry_latched_release
from roboscenario import laundry_rover_release as gate


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "RELEASE", tmp_path / "current.json")
    parent = tmp_path / "parent.json"
    parent.write_text("parent")
    monkeypatch.setattr(laundry_latched_release, "RELEASE", parent)
    monkeypatch.setattr(laundry_latched_release, "verify", lambda: dict(scene_sha256="room"))
    for name in gate.SOURCES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    robot = tmp_path / "runs/material-robots/laundry-rover-v1/manifest.json"
    robot.parent.mkdir(parents=True)
    robot.write_text("robot")
    hashes = gate.implementation_hashes()
    common = dict(passed=True, recording=False, generated_episodes=0, scene_sha256="room", native_model_sha256="model")
    native = dict(
        common,
        source_sha256={name: hashes["src/roboscenario/" + name] for name in gate.NATIVE_SOURCES},
        original_textile_topology_and_latches_unchanged=True,
        scratch_planning_preserves_executing_state=True,
        native_drive_distance_m=0.01,
    )
    views = dict(common, implementation_sha256=hashes, executing_solver_caches_unchanged=True, cameras_are_native_robot_mounts=True)
    browser = dict(common, implementation_sha256=hashes, native_control_cycle_completed=True, manual_robot_mode_exclusion=True)
    evidence = {}
    for name, receipt in (("native", native), ("views", views), ("browser", browser)):
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(receipt))
        evidence[name] = dict(path=path.name, sha256=gate.digest(path))
    release = dict(
        schema="roboscenario-laundry-rover-release-v1", native_backend="mujoco-4.1.0",
        implementation_sha256=hashes, robot_grasp_qualified=False, recording=False, generated_episodes=0,
        scene_sha256="room", native_model_sha256="model", parent_release_sha256=gate.digest(parent),
        robot_source_manifest_sha256=gate.digest(robot), evidence=evidence,
    )
    gate.RELEASE.write_text(json.dumps(release))
    return tmp_path, release


def test_source_and_parent_drift_disable_the_current_rover(candidate):
    root, _ = candidate
    assert gate.verify("room") and gate.available("room")
    assert not gate.available("other-room")
    (root / gate.SOURCES[0]).write_text("changed")
    assert not gate.available("room")


@pytest.mark.parametrize("name,field,value", [
    ("native", "source_sha256", {}),
    ("native", "native_drive_distance_m", 0),
    ("native", "original_textile_topology_and_latches_unchanged", False),
    ("views", "executing_solver_caches_unchanged", False),
    ("views", "native_model_sha256", "different"),
    ("browser", "native_control_cycle_completed", False),
    ("browser", "manual_robot_mode_exclusion", False),
    ("browser", "generated_episodes", 1),
])
def test_rehashed_invalid_receipt_still_does_not_qualify(candidate, name, field, value):
    root, release = candidate
    path = root / (name + ".json")
    receipt = json.loads(path.read_text())
    receipt[field] = value
    path.write_text(json.dumps(receipt))
    release["evidence"][name]["sha256"] = gate.digest(path)
    gate.RELEASE.write_text(json.dumps(release))
    assert not gate.available("room")


def test_removed_receipt_and_changed_parent_fail_closed(candidate):
    root, _ = candidate
    (root / "parent.json").write_text("changed")
    assert not gate.available("room")
    (root / "parent.json").write_text("parent")
    assert gate.available("room")
    (root / "views.json").unlink()
    assert not gate.available("room")
