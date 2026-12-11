"""Exact native, camera and browser gate for the current laundry rover."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/laundry-rover-current.json"
SOURCES = (
    "src/roboscenario/laundry_rover_control.py",
    "src/roboscenario/laundry_rover_view.py",
    "src/roboscenario/laundry_rover_web.py",
    "src/roboscenario/laundry_rover_release.py",
    "src/roboscenario/material_rover_scene.py",
    "src/roboscenario/material_rover_control.py",
    "src/roboscenario/material_robot_ik.py",
    "src/roboscenario/material_collision_geometry.py",
    "src/roboscenario/material_rover_view.py",
    "src/roboscenario/laundry_latched_scene.py",
    "src/roboscenario/laundry-web.js",
    "src/roboscenario/laundry-web.html",
    "src/roboscenario/laundry-rover-web.js",
    "scripts/open-laundry-robot.sh",
)
NATIVE_SOURCES = (
    "laundry_rover_control.py", "material_rover_control.py", "material_rover_scene.py",
    "material_robot_ik.py", "material_collision_geometry.py", "laundry_latched_scene.py",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name: digest(ROOT / name) for name in SOURCES}


def verify(scene_sha256=None, *, path=None):
    from . import laundry_latched_release

    parent = laundry_latched_release.verify()
    release = json.loads(Path(path or RELEASE).read_text())
    if (
        release.get("schema") != "roboscenario-laundry-rover-release-v1"
        or release.get("native_backend") != "mujoco-4.1.0"
        or release.get("implementation_sha256") != implementation_hashes()
        or release.get("robot_grasp_qualified") is not False
        or release.get("recording") is not False
        or release.get("generated_episodes") != 0
        or release.get("scene_sha256") != parent["scene_sha256"]
        or scene_sha256 is not None and release["scene_sha256"] != scene_sha256
    ):
        raise ValueError("Current laundry rover differs from its qualification")
    if digest(laundry_latched_release.RELEASE) != release["parent_release_sha256"]:
        raise ValueError("The qualified laundry release changed")
    if digest(ROOT / "runs/material-robots/laundry-rover-v1/manifest.json") != release["robot_source_manifest_sha256"]:
        raise ValueError("The qualified native robot source changed")
    if set(release["evidence"]) != {"native", "views", "browser"}:
        raise ValueError("Laundry rover requires native, camera and actual browser evidence")
    receipts = {}
    for name, reference in release["evidence"].items():
        target = (ROOT / reference["path"]).resolve()
        if not target.is_relative_to(ROOT) or digest(target) != reference["sha256"]:
            raise ValueError("Laundry rover qualification receipt changed")
        receipt = json.loads(target.read_text())
        if (
            receipt.get("passed") is not True
            or receipt.get("recording") is not False
            or receipt.get("generated_episodes") != 0
            or receipt.get("scene_sha256") != release["scene_sha256"]
            or receipt.get("native_model_sha256") != release["native_model_sha256"]
        ):
            raise ValueError("Laundry rover evidence did not qualify this exact model: " + name)
        receipts[name] = receipt
    if set(receipts["native"]["source_sha256"]) != set(NATIVE_SOURCES):
        raise ValueError("Native rover evidence must identify every physical implementation")
    for name, expected in receipts["native"]["source_sha256"].items():
        if digest(ROOT / "src/roboscenario" / name) != expected:
            raise ValueError("Native rover evidence predates the current implementation")
    for name in ("views", "browser"):
        if receipts[name].get("implementation_sha256") != release["implementation_sha256"]:
            raise ValueError("Camera/browser evidence predates the current rover")
    if receipts["views"].get("executing_solver_caches_unchanged") is not True:
        raise ValueError("Laundry rover cameras must preserve executing dynamics")
    if receipts["views"].get("cameras_are_native_robot_mounts") is not True:
        raise ValueError("Laundry rover cameras must retain their native robot mounts")
    if (
        receipts["native"].get("original_textile_topology_and_latches_unchanged") is not True
        or receipts["native"].get("scratch_planning_preserves_executing_state") is not True
        or receipts["native"].get("native_drive_distance_m", 0) <= 0.005
    ):
        raise ValueError("Laundry rover native preservation or drive check is incomplete")
    if receipts["browser"].get("native_control_cycle_completed") is not True:
        raise ValueError("Laundry rover browser control cycle is incomplete")
    if receipts["browser"].get("manual_robot_mode_exclusion") is not True:
        raise ValueError("Laundry rover browser must check manual/robot mode handoff")
    return release


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False
