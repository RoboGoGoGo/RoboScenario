"""Single current laundry lock extension, verified against its base room and checks."""

import hashlib
import json
from pathlib import Path

from . import laundry_current
from .laundry_latched_scene import resolve_latched_room

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/laundry-latches-current.json"
SOURCES = (
    "appliance_latch.py",
    "laundry_latched_scene.py",
    "laundry_latched_runtime.py",
    "laundry_latched_interactive.py",
    "laundry_latched_worker.py",
    "laundry_latched_release.py",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {
        **{name: digest(Path(__file__).with_name(name)) for name in SOURCES},
        "scripts/open-laundry-latched.sh": digest(ROOT / "scripts/open-laundry-latched.sh"),
    }


def verify(*, path=None):
    release = json.loads(Path(path or RELEASE).read_text())
    if (
        release.get("schema") != "roboscenario-laundry-latches-release-v1"
        or release.get("implementation_sha256") != implementation_hashes()
    ):
        raise ValueError("Current laundry latch implementation differs from qualification")
    if not laundry_current.available():
        raise ValueError("The base laundry qualification is unavailable")
    parent = laundry_current.resolve_room()
    scene = resolve_latched_room()
    if (
        parent.lock()["scene_sha256"] != release["source_scene_sha256"]
        or scene.lock()["scene_sha256"] != release["scene_sha256"]
        or digest_bytes(scene.xml.encode()) != release["native_model_sha256"]
    ):
        raise ValueError("Current laundry latch assets or model differ from qualification")
    if set(release["evidence"]) != {"mechanism", "room", "interactive", "browser"}:
        raise ValueError(
            "Require independent mechanism, full-room, incremental-control and browser checks"
        )
    receipts = {}
    for name, reference in release["evidence"].items():
        target = (ROOT / reference["path"]).resolve()
        if not target.is_relative_to(ROOT) or digest(target) != reference["sha256"]:
            raise ValueError("Current laundry latch evidence changed")
        receipt = json.loads(target.read_text())
        if receipt.get("passed") is not True or receipt.get("recording") is not False:
            raise ValueError("Current laundry latch evidence did not pass")
        receipts[name] = receipt
    for name, sha in receipts["room"]["source_sha256"].items():
        if sha != release["implementation_sha256"][name]:
            raise ValueError("The full-room latch qualification is stale")
    if (
        receipts["mechanism"]["source_sha256"]["appliance_latch.py"]
        != release["implementation_sha256"]["appliance_latch.py"]
    ):
        raise ValueError("The native latch-mechanism qualification is stale")
    interactive = receipts["interactive"]
    for name, sha in interactive["source_sha256"].items():
        if sha != release["implementation_sha256"][name]:
            raise ValueError("The incremental native latch controller changed")
    if not all(
        interactive.get(key) is True
        for key in ("nonblocking_stop", "native_stable_stop_before_unlock", "opening_after_unlock")
    ):
        raise ValueError("Require incremental braking and native stop-before-open evidence")
    browser = receipts["browser"]
    room = receipts["room"]
    if (
        room.get("source_scene_sha256") != release["source_scene_sha256"]
        or room.get("scene_sha256") != release["scene_sha256"]
        or room.get("native_model_sha256") != release["native_model_sha256"]
        or any(room.get("native_warnings", [1]))
    ):
        raise ValueError(
            "The full-room native latch model or source room differs from qualification"
        )
    if (
        browser.get("implementation_sha256") != release["implementation_sha256"]
        or browser.get("scene_sha256") != release["scene_sha256"]
        or browser.get("native_model_sha256") != release["native_model_sha256"]
    ):
        raise ValueError("Browser did not observe the current laundry latch implementation")
    if (
        not all(
            browser.get(key) is True
            for key in (
                "native_latches_engaged",
                "native_stable_stop_before_unlock",
                "doors_reopened_after_stop",
            )
        )
        or browser.get("new_jobs") != 0
    ):
        raise ValueError("Require complete frontend latch, braking and reopening checks")
    if (
        receipts["room"].get("original_physical_fields_exact") is not True
        or receipts["room"].get("inactive_latch_native_state_bit_exact_steps", 0) < 250
    ):
        raise ValueError("Require exact base-room physical fields and inactive native state parity")
    return release


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def available():
    try:
        verify()
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False
