import hashlib
import json
from types import SimpleNamespace

import pytest

from roboscenario import laundry_latched_release as gate


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "RELEASE", tmp_path / "current.json")
    monkeypatch.setattr(gate.laundry_current, "available", lambda: True)
    monkeypatch.setattr(
        gate.laundry_current,
        "resolve_room",
        lambda: SimpleNamespace(lock=lambda: dict(scene_sha256="source")),
    )
    monkeypatch.setattr(
        gate,
        "resolve_latched_room",
        lambda: SimpleNamespace(xml="<native/>", lock=lambda: dict(scene_sha256="latched")),
    )
    hashes = {name: name + "-sha" for name in (*gate.SOURCES, "scripts/open-laundry-latched.sh")}
    monkeypatch.setattr(gate, "implementation_hashes", lambda: hashes.copy())
    model = hashlib.sha256(b"<native/>").hexdigest()
    release = dict(
        schema="roboscenario-laundry-latches-release-v1",
        implementation_sha256=hashes.copy(),
        source_scene_sha256="source",
        scene_sha256="latched",
        native_model_sha256=model,
        evidence={},
    )
    for name in ("mechanism", "room", "interactive", "browser"):
        receipt = dict(passed=True, recording=False)
        if name == "mechanism":
            receipt["source_sha256"] = {"appliance_latch.py": hashes["appliance_latch.py"]}
        elif name in ("room", "interactive"):
            keys = ["appliance_latch.py", "laundry_latched_runtime.py", "laundry_latched_scene.py"]
            if name == "interactive":
                keys.append("laundry_latched_interactive.py")
                receipt.update(
                    nonblocking_stop=True,
                    native_stable_stop_before_unlock=True,
                    opening_after_unlock=True,
                )
            else:
                receipt.update(
                    source_scene_sha256="source",
                    scene_sha256="latched",
                    native_model_sha256=model,
                    original_physical_fields_exact=True,
                    inactive_latch_native_state_bit_exact_steps=250,
                    native_warnings=[0] * 7,
                )
            receipt["source_sha256"] = {key: hashes[key] for key in keys}
        else:
            receipt.update(
                implementation_sha256=hashes.copy(),
                scene_sha256="latched",
                native_model_sha256=model,
                native_latches_engaged=True,
                native_stable_stop_before_unlock=True,
                doors_reopened_after_stop=True,
                new_jobs=0,
            )
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(receipt))
        release["evidence"][name] = dict(path=path.name, sha256=gate.digest(path))

    def save():
        gate.RELEASE.write_text(json.dumps(release))

    save()
    return tmp_path, release, save


def test_matching_native_room_and_control_evidence_enable_extension(candidate):
    assert gate.available()


@pytest.mark.parametrize(
    "name,field,value",
    [
        ("room", "native_model_sha256", "stale"),
        ("room", "inactive_latch_native_state_bit_exact_steps", 0),
        ("room", "native_warnings", [1]),
        ("interactive", "nonblocking_stop", False),
        ("browser", "new_jobs", 1),
        ("browser", "native_stable_stop_before_unlock", False),
    ],
)
def test_matching_file_hash_cannot_hide_failed_or_stale_evidence(candidate, name, field, value):
    root, release, save = candidate
    path = root / (name + ".json")
    receipt = json.loads(path.read_text())
    receipt[field] = value
    path.write_text(json.dumps(receipt))
    release["evidence"][name]["sha256"] = gate.digest(path)
    save()
    assert not gate.available()


def test_missing_base_qualification_disables_current_extension(candidate, monkeypatch):
    monkeypatch.setattr(gate.laundry_current, "available", lambda: False)
    assert not gate.available()


def test_changed_controller_or_evidence_bytes_disable_extension(candidate):
    root, release, save = candidate
    release["implementation_sha256"]["laundry_latched_interactive.py"] = "stale"
    save()
    assert not gate.available()
    release["implementation_sha256"] = gate.implementation_hashes()
    save()
    (root / "browser.json").write_text("replaced")
    assert not gate.available()
