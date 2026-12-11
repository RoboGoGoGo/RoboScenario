"""One exact current sewn-garment material profile; no room-promotion claim."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "material_detail/sewn-cotton-tee-current.json"
SOURCES = (
    "sewn_garment.py",
    "garment_grip.py",
    "garment_ramped_grip.py",
    "sewn_garment_scene.py",
    "garment_appearance.py",
    "garment_profile.py",
    "room_pbr.py",
    "native_snapshot.py",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name: digest(Path(__file__).with_name(name)) for name in SOURCES}


def verify(*, path=None):
    from .sewn_garment_scene import RUNTIME, checked_runtime

    release = json.loads(Path(path or RELEASE).read_text())
    if (
        release.get("schema") != "roboscenario-sewn-garment-release-v1"
        or release.get("implementation_sha256") != implementation_hashes()
        or release.get("native_backend") != "mujoco-4.1.0"
    ):
        raise ValueError("Current sewn-garment implementation differs from its qualification")
    runtime = checked_runtime()
    if (
        digest(RUNTIME / "manifest.json") != release["runtime_manifest_sha256"]
        or release["native_model_sha256"] != runtime["native_model_sha256"]
    ):
        raise ValueError("Current sewn-garment reset/model differs from qualification")
    if (
        release.get("robot_grasp_qualified") is not False
        or release.get("room_integration_qualified") is not False
        or release.get("recording") is not False
    ):
        raise ValueError("Keep garment handling, robot grasp and room integration scopes distinct")
    if set(release["evidence"]) != {"handling", "view", "browser"}:
        raise ValueError("Require native handling, view and browser evidence")
    receipts = {}
    for name, reference in release["evidence"].items():
        target = (ROOT / reference["path"]).resolve()
        if not target.is_relative_to(ROOT) or digest(target) != reference["sha256"]:
            raise ValueError("Sewn-garment evidence changed")
        receipt = json.loads(target.read_text())
        if receipt.get("passed") is not True or receipt.get("recording") is not False:
            raise ValueError("Sewn-garment evidence did not pass")
        receipts[name] = receipt
    if receipts["browser"].get("implementation_sha256") != release["implementation_sha256"]:
        raise ValueError("Browser did not observe the current garment implementation")
    handling, view, browser = (receipts[name] for name in ("handling", "view", "browser"))
    if (
        handling.get("handling_checked_every_native_step") is not True
        or not 0 <= handling.get("peak_native_step_edge_strain", float("inf")) < 0.05
        or handling.get("maximum_manual_force_n") != 3.0
        or handling.get("no_node_pins") is not True
        or handling.get("no_pose_edits") is not True
        or set(handling["source_sha256"])
        != {"sewn_garment.py", "garment_grip.py", "garment_ramped_grip.py"}
        or view.get("executing_solver_caches_unchanged") is not True
        or browser.get("complete_hem_lift_and_release") is not True
        or browser.get("reset_exact") is not True
        or browser.get("camera_and_snapshot_state_unchanged") is not True
        or browser.get("new_jobs") != 0
    ):
        raise ValueError(
            "Require native-step handling and complete state-preserving browser evidence"
        )
    if any(r["native_model_sha256"] != release["native_model_sha256"] for r in receipts.values()):
        raise ValueError("Sewn-garment native model identity differs between checks")
    for name, expected in receipts["handling"]["source_sha256"].items():
        if expected != release["implementation_sha256"][name]:
            raise ValueError("Garment handling qualification is stale")
    for name, expected in receipts["view"]["implementation_sha256"].items():
        if expected != release["implementation_sha256"][name]:
            raise ValueError("Garment view qualification is stale")
    return release


def available():
    try:
        verify()
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def make_scene():
    from .sewn_garment_scene import SewnGarmentScene

    candidate = os.environ.get("ROBOSCENARIO_GARMENT_CANDIDATE") == "1"
    if not candidate:
        verify()

    class CheckedGarmentScene(SewnGarmentScene):
        def __init__(self):
            self.profile_sources = implementation_hashes()
            super().__init__()

        def frame(self):
            return {
                **super().frame(),
                "candidate": candidate,
                "current_material_profile": not candidate,
                "implementation_sha256": self.profile_sources,
                "robot_grasp_qualified": False,
                "room_integration_qualified": False,
            }

    return CheckedGarmentScene()
