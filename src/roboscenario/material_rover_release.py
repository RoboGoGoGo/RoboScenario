"""Exact release gate for the limited current-bedroom rover control capability."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/bedroom-rover-current.json"
SOURCES = (
    "src/roboscenario/material_rover_scene.py",
    "src/roboscenario/material_rover_control.py",
    "src/roboscenario/material_robot_ik.py",
    "src/roboscenario/material_collision_geometry.py",
    "src/roboscenario/material_rover_view.py",
    "src/roboscenario/material_rover_web.py",
    "src/roboscenario/material_rover_release.py",
    "src/roboscenario/laundry-web.js",
    "src/roboscenario/laundry-web.html",
    "scripts/open-bedroom-robot.sh",
    "scripts/open-stocked-kitchen.sh",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name: digest(ROOT / name) for name in SOURCES}


def verify(scene_sha256=None, *, path=None):
    path = Path(path or RELEASE)
    release = json.loads(path.read_text())
    if (
        release.get("schema") != "roboscenario-bedroom-rover-release-v1"
        or release.get("native_backend") != "mujoco-4.1.0"
        or release.get("implementation_sha256") != implementation_hashes()
        or release.get("robot_grasp_qualified") is not False
        or release.get("recording") is not False
        or release.get("generated_episodes") != 0
    ):
        raise ValueError("Current bedroom rover implementation differs from its qualification")
    if scene_sha256 is not None and release["scene_sha256"] != scene_sha256:
        raise ValueError("Current bedroom and qualified rover room differ")
    parent = Path(__file__).with_name("assets") / "room_detail/bedroom-material-current.json"
    if digest(parent) != release["parent_release_sha256"]:
        raise ValueError("The qualified bedroom material release changed")
    robot = ROOT / "runs/material-robots/rover-v1/manifest.json"
    if digest(robot) != release["robot_source_manifest_sha256"]:
        raise ValueError("The qualified robot source changed")
    evidence = release["evidence"]
    if set(evidence) != {"model", "controls", "drive", "geometry", "browser"}:
        raise ValueError("Bedroom rover needs all five qualification receipts")
    receipts = {}
    for name, reference in evidence.items():
        target = (ROOT / reference["path"]).resolve()
        if not target.is_relative_to(ROOT) or digest(target) != reference["sha256"]:
            raise ValueError("Bedroom rover qualification receipt changed: " + name)
        receipt = json.loads(target.read_text())
        if receipt.get("passed") is not True or receipt.get("recording") is not False:
            raise ValueError("Bedroom rover qualification did not pass: " + name)
        receipts[name] = receipt
    if receipts["browser"].get("implementation_sha256") != release["implementation_sha256"]:
        raise ValueError("Browser did not observe the exact rover implementation")
    if receipts["browser"]["current_scene_identity"]["sha256"] != release["scene_sha256"]:
        raise ValueError("Browser did not observe the current material room")
    if receipts["browser"].get("native_model_sha256") != release["native_model_sha256"]:
        raise ValueError("Browser and qualified composed native model differ")
    if (
        receipts["drive"]["scene_sha256"] != release["scene_sha256"]
        or receipts["geometry"]["room_scene_sha256"] != release["scene_sha256"]
    ):
        raise ValueError("Native rover checks did not use the current material room")
    names = (
        "material_rover_scene.py",
        "material_rover_control.py",
        "material_robot_ik.py",
        "material_collision_geometry.py",
    )
    current = {name: release["implementation_sha256"]["src/roboscenario/" + name] for name in names}
    if any(receipts[name].get("source_sha256") != current for name in ("controls", "drive")):
        raise ValueError("Native controller checks predate this implementation")
    if receipts["model"]["composed_native_sha256"] != release["native_model_sha256"]:
        raise ValueError("Robot/room composition changed after physical field checks")
    return release


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False
