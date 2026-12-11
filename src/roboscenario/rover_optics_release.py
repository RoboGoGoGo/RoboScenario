"""Exact gate for the current laundry's physically unobstructed wrist optics."""

import json
from pathlib import Path

from . import laundry_rover_release as parent

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/laundry-optics-current.json"
SOURCES = (
    "src/roboscenario/rover_optics.py", "src/roboscenario/rover_optical_view.py",
    "src/roboscenario/rover_optics_web.py", "src/roboscenario/rover_optics_release.py",
    "src/roboscenario/laundry-web.js", "src/roboscenario/laundry-web.html",
    "src/roboscenario/laundry-rover-web.js", "scripts/open-laundry-optics.sh",
)


def implementation_hashes():
    return {name:parent.digest(ROOT/name) for name in SOURCES}


def verify(scene_sha256=None, *, path=None):
    base = parent.verify(scene_sha256)
    release = json.loads(Path(path or RELEASE).read_text())
    if (
        release.get("schema") != "roboscenario-laundry-optics-release-v1"
        or release.get("native_backend") != "mujoco-4.1.0"
        or release.get("implementation_sha256") != implementation_hashes()
        or release.get("parent_release_sha256") != parent.digest(parent.RELEASE)
        or release.get("parent_native_model_sha256") != base["native_model_sha256"]
        or release.get("scene_sha256") != base["scene_sha256"]
        or release.get("recording") is not False or release.get("generated_episodes") != 0
        or release.get("robot_grasp_qualified") is not False
        or release.get("hardware_camera_calibrated") is not False
    ):
        raise ValueError("The current optical implementation differs from its qualification")
    if set(release["evidence"]) != {"native","views","browser"}:
        raise ValueError("Optics require native ray, actual rendering and browser evidence")
    receipts = {}
    for name, reference in release["evidence"].items():
        target = (ROOT/reference["path"]).resolve()
        if not target.is_relative_to(ROOT) or parent.digest(target) != reference["sha256"]:
            raise ValueError("Optical qualification receipt changed")
        receipt = json.loads(target.read_text())
        if receipt.get("passed") is not True or receipt.get("native_model_sha256") != release["native_model_sha256"] or receipt.get("scene_sha256") != release["scene_sha256"]:
            raise ValueError("Optical evidence does not qualify this native model")
        if receipt.get("recording") is not False or receipt.get("generated_episodes") != 0:
            raise ValueError("Optical qualification must not generate episodes")
        receipts[name] = receipt
    native = receipts["native"]
    if (
        native["source_sha256"].get("rover_optics.py") != implementation_hashes()[SOURCES[0]]
        or native.get("parent_native_model_sha256") != base["native_model_sha256"]
        or native.get("physical_fields_bit_exact") is not True
        or native.get("complete_integration_state_preserved") is not True
        or native.get("matched_trajectory_bit_exact") is not True
        or native.get("matched_native_trajectory_steps",0) < 250
        or native.get("installed_view_fields_consistent") is not True
        or native.get("native_cartesian_command_accepted") is not True
        or native["corrected"].get("clear") is not True
        or native["corrected"].get("finger_workspace_visible") is not True
        or len(native["corrected"].get("finger_workspace_rays",[])) != 27
        or not all(row.get("visible") is True for row in native["corrected"].get("finger_workspace_rays",[]))
        or abs(native["corrected"]["native_near_clip_m"]-.005)>1e-6
        or abs(native["corrected"]["native_far_clip_m"]-30)>1e-4
    ):
        raise ValueError("Native optical clearance or physical preservation is incomplete")
    for name in ("views","browser"):
        if receipts[name].get("implementation_sha256") != implementation_hashes():
            raise ValueError("Optical rendering evidence predates this implementation")
    if abs(receipts["views"].get("native_frustum_near_m",0)-.005)>1e-6:
        raise ValueError("Rendering must use the qualified near plane")
    if (
        receipts["views"].get("executing_solver_caches_unchanged") is not True
        or receipts["views"].get("cameras_are_native_robot_mounts") is not True
        or receipts["views"].get("corrected_optics") is not True
        or receipts["browser"].get("native_control_cycle_completed") is not True
        or receipts["browser"].get("manual_robot_mode_exclusion") is not True
    ):
        raise ValueError("Optical view preservation or browser control qualification is incomplete")
    if receipts["browser"].get("corrected_optics") is not True:
        raise ValueError("The browser did not observe corrected native optics")
    return release


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError,ValueError,TypeError,KeyError):
        return False
