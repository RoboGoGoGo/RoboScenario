import hashlib
import json
import shutil
from pathlib import Path

import pytest

from roboscenario.native_switch_web import checked_resources

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def switches(tmp_path):
    source = ROOT / "runs/bedroom-native-switch-visuals-v2"
    for name in ("qualification.json", "switches.json", "prepare-native-switch-visuals.py"):
        shutil.copyfile(source / name, tmp_path / name)
    return tmp_path


def check(folder):
    descriptor = json.loads((folder / "switches.json").read_text())
    return checked_resources(folder, room="bedroom",
        artifact_sha256=descriptor["artifact_manifest_sha256"])


def test_native_switch_resources_reject_modified_descriptor(switches):
    assert set(check(switches)["switches"]) == {"bedside-lamp", "desk-lamp"}
    descriptor = switches / "switches.json"
    descriptor.write_text(descriptor.read_text() + " ")
    with pytest.raises(ValueError, match="resource changed"):
        check(switches)


def test_native_switch_resources_reject_self_consistent_wrong_room(switches):
    descriptor = switches / "switches.json"
    data = json.loads(descriptor.read_text())
    data["room"] = "living-room"
    descriptor.write_text(json.dumps(data))
    receipt = switches / "qualification.json"
    data = json.loads(receipt.read_text())
    data["resources_sha256"]["switches.json"] = hashlib.sha256(descriptor.read_bytes()).hexdigest()
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="descriptor and qualification differ"):
        check(switches)


def test_native_switch_resources_reject_path_outside_artifact(switches):
    receipt = switches / "qualification.json"
    data = json.loads(receipt.read_text())
    data["resources_sha256"]["../untrusted"] = "unused"
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="resource changed"):
        check(switches)
