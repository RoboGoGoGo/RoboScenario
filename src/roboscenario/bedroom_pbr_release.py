"""Exact release gate for detailed bedroom observations and native interaction."""

import hashlib
import json
from pathlib import Path

from . import bedroom_current_materials, material_rover_release

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets")/"room_detail/bedroom-pbr-current.json"
SOURCES = tuple("src/roboscenario/"+name for name in (
    "bedroom_pbr_release.py", "bedroom_pbr_view.py", "bedroom_pbr_manual.py", "bedroom_pbr_web.py",
    "native_pose.py", "native_projection.py", "workspace-pbr.js", "workspace-native-rods.js",
    "bedroom-pbr-web.js", "laundry-web.js", "laundry-web.html",
    "native_switch_web.py", "workspace-native-switches.js", "native-switches-web.js")) + (
    "scripts/open-bedroom-pbr.sh", "scripts/open-bedroom-pbr-manual.sh")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name:digest(ROOT/name) for name in SOURCES}


def checked(reference):
    path = (ROOT/reference["path"]).resolve()
    if not path.is_relative_to(ROOT) or digest(path) != reference["sha256"]:
        raise ValueError("Detailed bedroom evidence changed")
    return path


def require_flags(value, names, message):
    if not all(value.get(name) is True for name in names):
        raise ValueError(message)


def verify(scene_sha256=None, *, path=None):
    robot = material_rover_release.verify(scene_sha256)
    manual = bedroom_current_materials.receipt()
    release = json.loads(Path(path or RELEASE).read_text())
    hashes = implementation_hashes()
    if (release.get("schema") != "roboscenario-bedroom-pbr-release-v1"
        or release.get("native_backend") != "mujoco-4.1.0"
        or release.get("implementation_sha256") != hashes
        or release.get("parent_robot_release_sha256") != digest(material_rover_release.RELEASE)
        or release.get("parent_manual_release_sha256") != digest(bedroom_current_materials.RELEASE)
        or release.get("scene_sha256") != robot["scene_sha256"]
        or release.get("scene_sha256") != manual["scene_sha256"]
        or release.get("native_model_sha256") != robot["native_model_sha256"]
        or release.get("manual_native_model_sha256") != manual["native_model_sha256"]):
        raise ValueError("Detailed bedroom implementation or native parents changed")
    for name in ("recording", "robot_grasp_qualified", "physical_material_calibrated", "source_visual_decimation"):
        if release.get(name) is not False:
            raise ValueError("Detailed appearance does not grant additional physical capabilities")
    if release.get("generated_episodes") != 0:
        raise ValueError("This visual qualification does not generate episodes")
    artifact = (ROOT/release["artifact"]["path"]).resolve()
    if not artifact.is_relative_to(ROOT):
        raise ValueError("Keep the qualified bedroom artifact inside this checkout")
    for name, file in (("manifest_sha256",artifact/"manifest.json"),
        ("qualification_sha256",artifact.parent/"qualification.json"),
        ("validation_sha256",artifact/"khronos-validation.json")):
        if digest(file) != release["artifact"][name]:
            raise ValueError("Detailed bedroom visual qualification changed")
    manifest = json.loads((artifact/"manifest.json").read_text())
    qualification = json.loads((artifact.parent/"qualification.json").read_text())
    validation = json.loads((artifact/"khronos-validation.json").read_text())
    require_flags(qualification, ("passed", "imported_positions_normals_uv_bit_exact",
        "all_visible_native_geometry_included", "original_native_geometry_buffer_prefix_unchanged"),
        "Full native visual geometry preservation is incomplete")
    if (qualification["native_model_sha256"] != robot["native_model_sha256"]
        or qualification["scene_sha256"] != release["scene_sha256"]
        or qualification["imported_visual_triangles"] != 3159025
        or manifest.get("source_visual_decimation") is not False or manifest.get("physics_changed") is not False
        or manifest["architectural_appearance"].get("geometry_positions_normals_unchanged") is not True
        or len(manifest["architectural_appearance"]["authored"]) != 8
        or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]):
        raise ValueError("Bedroom architecture, native geometry or glTF checks are incomplete")
    for name, expected in manifest["files_sha256"].items():
        target = (artifact/name).resolve()
        if not target.is_relative_to(artifact) or digest(target) != expected:
            raise ValueError("A detailed bedroom visual resource changed")
    if set(release["evidence"]) != {"pose", "robot_native", "manual_native", "browser", "assets_browser", "switch_browser"}:
        raise ValueError("Require native pose/control and complete workspace/asset browser evidence")
    evidence = {name:json.loads(checked(ref).read_text()) for name,ref in release["evidence"].items()}
    for name, receipt in evidence.items():
        model = manual["native_model_sha256"] if name in ("manual_native", "assets_browser", "switch_browser") else robot["native_model_sha256"]
        scene = receipt.get("scene_sha256", receipt.get("current_scene_identity",{}).get("sha256"))
        if (receipt.get("passed") is not True or scene != release["scene_sha256"]
            or receipt.get("native_model_sha256") != model or receipt.get("recording") is not False
            or receipt.get("generated_episodes") != 0):
            raise ValueError("Bedroom qualification names a different model or scope: "+name)
    pose = evidence["pose"]
    require_flags(pose, ("complete_integration_state_and_solver_caches_unchanged",
        "independent_current_qpos_forward_parity", "native_rod_and_shell_positions_preserved"),
        "Bedroom native linen/cord observer qualification is incomplete")
    if pose["source_sha256"] != hashes["src/roboscenario/native_pose.py"] or pose["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]:
        raise ValueError("Bedroom native pose bridge changed")
    native = evidence["robot_native"]
    require_flags(native, ("complete_matched_integration_state_bit_exact", "executing_solver_caches_bit_exact",
        "original_native_camera_images_bit_exact", "actual_native_fixed_and_orbit_projections_match"),
        "Bedroom robot control/camera preservation is incomplete")
    if len(native["rows"]) < 10 or native["pbr_identity"]["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]:
        raise ValueError("Incomplete native robot command trace")
    for name, sha in native["source_sha256"].items():
        if hashes.get("src/roboscenario/"+name) != sha:
            raise ValueError("Bedroom robot observer source changed")
    native_manual = evidence["manual_native"]
    require_flags(native_manual, ("complete_matched_integration_state_bit_exact", "executing_solver_caches_bit_exact",
        "fixture_and_native_linen_and_phone_controls_compared", "actual_native_camera_projections_match",
        "preview_camera_requests_do_not_step_physics"), "Bedroom manual native preservation is incomplete")
    if (native_manual["source_sha256"] != hashes["src/roboscenario/bedroom_pbr_manual.py"]
        or native_manual["room_preview_cameras"] != 6 or native_manual["fixture_and_asset_preview_cameras"] != 36):
        raise ValueError("Bedroom preview/manual source qualification is incomplete")
    preview_path = checked(release["preview"])
    if digest(preview_path) != native_manual["preview_sha256"]:
        raise ValueError("Bedroom preview does not match native qualification")
    preview = json.loads(preview_path.read_text())
    if (preview["pbr_identity"]["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]
        or preview["pbr_identity"]["native_model_sha256"] != manual["native_model_sha256"]):
        raise ValueError("Bedroom preview and current native manual model differ")
    browser, assets = evidence["browser"], evidence["assets_browser"]
    require_flags(browser, ("manual_robot_mode_exclusion", "phone_layout", "front_and_wrist",
        "external_scene_camera", "scene_orbit"), "Bedroom browser mode/camera checks are incomplete")
    if (browser.get("new_jobs") != 0 or browser.get("native_phone_cord_nodes") != 81
        or browser.get("native_phone_cord_edges") != 80 or browser.get("maximum_cord_endpoint_error_m",1) >= 1e-12
        or browser["preview_identity"]["implementation_sha256"] != preview["pbr_identity"]["implementation_sha256"]):
        raise ValueError("Browser did not verify the exact native cord and preview")
    for field, model, helper in (("robot_identity",robot["native_model_sha256"],"bedroom_pbr_view.py"),
        ("manual_identity",manual["native_model_sha256"],"bedroom_pbr_manual.py")):
        identity = browser[field]
        if identity["native_model_sha256"] != model or identity["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]:
            raise ValueError("Bedroom browser visual/native identity differs")
        for name in (helper, "native_pose.py", "native_projection.py"):
            if identity["implementation_sha256"].get(name) != hashes["src/roboscenario/"+name]:
                raise ValueError("Bedroom browser observed an older native helper")
    from .domestic_model import ROOMS

    expected_assets = {row["id"] for row in ROOMS["bedroom"]["props"]}
    if (len(assets.get("assets",[])) != len(expected_assets)
        or {row["id"] for row in assets["assets"]} != expected_assets
        or not all(row.get("picked") is True and row.get("placed") is True for row in assets["assets"])
        or assets.get("native_joint_fixtures") != 12 or assets.get("native_switches") != 2
        or assets.get("errors") != [] or assets.get("new_jobs") != 0):
        raise ValueError("Bedroom complete asset/fixture browser qualification is missing")
    if (assets.get("coupled_pbr") is not True
        or assets["pbr_identity"]["native_model_sha256"] != manual["native_model_sha256"]
        or assets["pbr_identity"]["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]):
        raise ValueError("The asset sweep did not use the qualified native detailed view")
    for name in ("bedroom_pbr_manual.py", "native_pose.py", "native_projection.py"):
        if assets["pbr_identity"]["implementation_sha256"].get(name) != hashes["src/roboscenario/"+name]:
            raise ValueError("The asset sweep observed an older manual worker")
    required_ui = {"src/roboscenario/"+name for name in (
        "workspace-pbr.js", "workspace-native-rods.js", "bedroom-pbr-web.js", "laundry-web.js")}
    vendor = (ROOT/"runs/room-renderer/node_modules/three").resolve()
    if json.loads((vendor/"package.json").read_text())["version"] != "0.187.0":
        raise ValueError("Bedroom renderer dependency version changed")
    for receipt in (browser,assets):
        loaded = receipt.get("renderer_source_sha256",{})
        if not required_ui.issubset(loaded) or sum(name.startswith("runs/room-renderer/node_modules/three/") for name in loaded) < 6:
            raise ValueError("Bedroom renderer source trace is incomplete")
        for name, sha in loaded.items():
            target = (ROOT/name).resolve()
            if name not in required_ui and not target.is_relative_to(vendor):
                raise ValueError("Unexpected bedroom renderer dependency")
            if digest(target) != sha:
                raise ValueError("Bedroom renderer source changed after qualification")
    from .native_switch_web import verify_browser_evidence

    switch_folder = checked(release["switch_visuals"]).parent
    if switch_folder != ROOT/"runs/bedroom-native-switch-visuals-v2":
        raise ValueError("Bedroom switch resources and served resources differ")
    verify_browser_evidence(switch_folder, evidence["switch_browser"], checkout=ROOT,
        room="bedroom", artifact_sha256=release["artifact"]["manifest_sha256"],
        scene_sha256=release["scene_sha256"], manual_model=manual["native_model_sha256"],
        robot_model=robot["native_model_sha256"])
    return release


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def current_preview(release=None):
    release = release or verify()
    result = json.loads(checked(release["preview"]).read_text())
    result["pbr_identity"]["current"] = True
    return result
