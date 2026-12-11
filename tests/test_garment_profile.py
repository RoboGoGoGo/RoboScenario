"""Current-profile gates must reject stale evidence without starting physics."""

import json

import pytest

from roboscenario import garment_profile as gate
from roboscenario import sewn_garment_scene


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "manifest.json").write_text("checked runtime\n")
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(sewn_garment_scene, "RUNTIME", runtime)
    monkeypatch.setattr(
        sewn_garment_scene, "checked_runtime", lambda: dict(native_model_sha256="native-model")
    )
    hashes = gate.implementation_hashes()
    release = dict(
        schema="roboscenario-sewn-garment-release-v1",
        implementation_sha256=hashes,
        native_backend="mujoco-4.1.0",
        runtime_manifest_sha256=gate.digest(runtime / "manifest.json"),
        native_model_sha256="native-model",
        robot_grasp_qualified=False,
        room_integration_qualified=False,
        recording=False,
        evidence={},
    )
    for name in ("handling", "view", "browser"):
        receipt = dict(passed=True, recording=False, native_model_sha256="native-model")
        if name == "handling":
            receipt.update(
                handling_checked_every_native_step=True,
                peak_native_step_edge_strain=0.01,
                maximum_manual_force_n=3.0,
                no_node_pins=True,
                no_pose_edits=True,
            )
            receipt["source_sha256"] = {
                k: hashes[k]
                for k in ("sewn_garment.py", "garment_grip.py", "garment_ramped_grip.py")
            }
        else:
            receipt["implementation_sha256"] = hashes
            if name == "view":
                receipt["executing_solver_caches_unchanged"] = True
            else:
                receipt.update(
                    complete_hem_lift_and_release=True,
                    reset_exact=True,
                    camera_and_snapshot_state_unchanged=True,
                    new_jobs=0,
                )
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(receipt))
        release["evidence"][name] = dict(path=path.name, sha256=gate.digest(path))
    path = tmp_path / "current.json"

    def save():
        path.write_text(json.dumps(release))
        return path

    monkeypatch.setattr(gate, "RELEASE", path)
    save()
    return tmp_path, release, save


def test_matching_native_evidence_enables_profile(candidate):
    assert gate.verify()["native_model_sha256"] == "native-model"
    assert gate.available()


def test_changed_evidence_bytes_disable_profile(candidate):
    root, _, _ = candidate
    (root / "browser.json").write_text("replaced")
    assert not gate.available()


@pytest.mark.parametrize("change", ["native_model", "failed", "recorded", "browser_source"])
def test_matching_receipt_hash_does_not_hide_stale_or_failed_evidence(candidate, change):
    root, release, save = candidate
    path = root / "browser.json"
    receipt = json.loads(path.read_text())
    if change == "native_model":
        receipt["native_model_sha256"] = "another-model"
    elif change == "failed":
        receipt["passed"] = False
    elif change == "recorded":
        receipt["recording"] = True
    else:
        receipt["implementation_sha256"]["sewn_garment_scene.py"] = "stale"
    path.write_text(json.dumps(receipt))
    release["evidence"]["browser"]["sha256"] = gate.digest(path)
    save()
    assert not gate.available()


def test_changed_physics_source_or_wider_scope_disables_profile(candidate):
    _, release, save = candidate
    release["implementation_sha256"]["garment_ramped_grip.py"] = "stale"
    save()
    assert not gate.available()
    release["implementation_sha256"] = gate.implementation_hashes()
    release["room_integration_qualified"] = True
    save()
    assert not gate.available()


def test_evidence_must_stay_inside_checkout(candidate):
    _, release, save = candidate
    release["evidence"]["view"]["path"] = "../outside.json"
    save()
    assert not gate.available()
