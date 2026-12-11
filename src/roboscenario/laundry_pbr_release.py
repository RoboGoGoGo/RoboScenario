"""Exact gate for current full-detail laundry presentation and native interaction."""

import hashlib
import json
from pathlib import Path

from . import laundry_latched_release, rover_optics_release

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets") / "room_detail/laundry-pbr-current.json"
SOURCES = (
    "src/roboscenario/laundry_pbr_release.py","src/roboscenario/laundry_pbr_view.py",
    "src/roboscenario/laundry_pbr_manual.py","src/roboscenario/laundry_pbr_web.py",
    "src/roboscenario/native_pose.py","src/roboscenario/native_projection.py",
    "src/roboscenario/workspace-pbr.js","src/roboscenario/laundry-pbr-web.js",
    "src/roboscenario/laundry-web.js","src/roboscenario/laundry-web.html",
    "src/roboscenario/laundry-rover-web.js","scripts/open-laundry-pbr.sh",
    "scripts/open-laundry-pbr-manual.sh",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name:digest(ROOT/name) for name in SOURCES}


def checked(reference):
    path = (ROOT/reference["path"]).resolve()
    if not path.is_relative_to(ROOT) or digest(path)!=reference["sha256"]:
        raise ValueError("Current PBR evidence or asset metadata changed")
    return path


def verify(scene_sha256=None,*,path=None):
    robot = rover_optics_release.verify(scene_sha256)
    manual = laundry_latched_release.verify()
    release = json.loads(Path(path or RELEASE).read_text())
    hashes = implementation_hashes()
    if (
        release.get("schema")!="roboscenario-laundry-pbr-release-v1"
        or release.get("native_backend")!="mujoco-4.1.0"
        or release.get("implementation_sha256")!=hashes
        or release.get("parent_optical_release_sha256")!=digest(rover_optics_release.RELEASE)
        or release.get("parent_manual_release_sha256")!=digest(laundry_latched_release.RELEASE)
        or release.get("scene_sha256")!=robot["scene_sha256"]
        or release.get("scene_sha256")!=manual["scene_sha256"]
        or release.get("native_model_sha256")!=robot["native_model_sha256"]
        or release.get("manual_native_model_sha256")!=manual["native_model_sha256"]
        or release.get("recording") is not False or release.get("generated_episodes")!=0
        or release.get("robot_grasp_qualified") is not False
        or release.get("physical_material_calibrated") is not False
        or release.get("source_visual_decimation") is not False
    ):
        raise ValueError("Current detailed laundry implementation differs from qualification")
    artifact = (ROOT/release["artifact"]["path"]).resolve()
    if not artifact.is_relative_to(ROOT):
        raise ValueError("Keep the qualified visual artifact in this checkout")
    manifest_path = artifact/"manifest.json"
    if digest(manifest_path)!=release["artifact"]["manifest_sha256"] or digest(artifact.parent/"qualification.json")!=release["artifact"]["qualification_sha256"] or digest(artifact/"khronos-validation.json")!=release["artifact"]["validation_sha256"]:
        raise ValueError("The detailed room artifact qualification changed")
    manifest = json.loads(manifest_path.read_text())
    qualification = json.loads((artifact.parent/"qualification.json").read_text())
    validation = json.loads((artifact/"khronos-validation.json").read_text())
    if (
        qualification.get("passed") is not True
        or qualification.get("native_model_sha256")!=robot["parent_native_model_sha256"]
        or qualification.get("scene_sha256")!=release["scene_sha256"]
        or qualification.get("imported_visual_triangles")!=1997955
        or qualification.get("imported_positions_normals_uv_bit_exact") is not True
        or qualification.get("all_visible_native_geometry_included") is not True
        or qualification.get("original_native_geometry_buffer_prefix_unchanged") is not True
        or manifest.get("source_visual_decimation") is not False
        or manifest.get("physics_changed") is not False
        or manifest["architectural_appearance"].get("geometry_positions_normals_unchanged") is not True
        or manifest["cad_finishes"].get("geometry_and_uv_unchanged") is not True
        or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]
    ):
        raise ValueError("Native visual geometry, material provenance or glTF qualification is incomplete")
    for name,expected in manifest["files_sha256"].items():
        target = (artifact/name).resolve()
        if not target.is_relative_to(artifact) or digest(target)!=expected:
            raise ValueError("A full-detail room visual resource changed")
    if set(release["evidence"])!={"robot_native","manual_native","browser","assets_browser"}:
        raise ValueError("Require native robot/manual and complete workspace/asset browser evidence")
    evidence = {name:json.loads(checked(ref).read_text()) for name,ref in release["evidence"].items()}
    for name,receipt in evidence.items():
        expected = manual["native_model_sha256"] if name in ("manual_native","assets_browser") else robot["native_model_sha256"]
        if receipt.get("passed") is not True or receipt.get("scene_sha256")!=release["scene_sha256"] or receipt.get("native_model_sha256")!=expected or receipt.get("recording") is not False or receipt.get("generated_episodes")!=0:
            raise ValueError("Detailed room evidence does not qualify its native scene")
    native = evidence["robot_native"]
    if (
        native.get("complete_matched_integration_state_bit_exact") is not True
        or native.get("executing_solver_caches_bit_exact") is not True
        or native.get("original_native_camera_images_bit_exact") is not True
        or native.get("actual_native_fixed_and_orbit_projections_match") is not True
        or len(native.get("rows",[]))<10
        or native["pbr_identity"]["artifact_manifest_sha256"]!=release["artifact"]["manifest_sha256"]
    ):
        raise ValueError("Native robot control or camera preservation is incomplete")
    if set(native["source_sha256"])!={"laundry_pbr_view.py","native_pose.py","native_projection.py"}:
        raise ValueError("Native observer source trace is incomplete")
    for name,sha in native["source_sha256"].items():
        if hashes.get("src/roboscenario/"+name)!=sha:
            raise ValueError("Native robot observer evidence predates this implementation")
    native_manual = evidence["manual_native"]
    if (
        native_manual.get("source_sha256")!=hashes["src/roboscenario/laundry_pbr_manual.py"]
        or native_manual.get("complete_matched_integration_state_bit_exact") is not True
        or native_manual.get("executing_solver_caches_bit_exact") is not True
        or native_manual.get("rigid_and_native_towel_controls_compared") is not True
        or native_manual.get("actual_native_camera_projections_match") is not True
        or native_manual.get("preview_camera_requests_do_not_step_physics") is not True
        or native_manual.get("room_preview_cameras")!=6
        or native_manual.get("fixture_and_asset_preview_cameras",0)<32
        or len(native_manual.get("rows",[]))<17
    ):
        raise ValueError("Native manual asset or preview qualification is incomplete")
    preview_path = checked(release["preview"])
    if native_manual["preview_sha256"]!=digest(preview_path):
        raise ValueError("Detailed preview does not match the manual native qualification")
    preview = json.loads(preview_path.read_text())
    for name in ("laundry_pbr_manual.py","native_pose.py","native_projection.py"):
        if preview["pbr_identity"]["implementation_sha256"].get(name)!=hashes["src/roboscenario/"+name]:
            raise ValueError("Detailed preview observer source changed")
    browser = evidence["browser"]
    if browser.get("native_control_cycle_completed") is not True or browser.get("manual_robot_mode_exclusion") is not True or browser.get("default_preview_coupled_pbr") is not True or not browser.get("manual_coupled_pbr") or not browser.get("coupled_pbr") or browser.get("new_jobs")!=0:
        raise ValueError("The browser did not exercise all detailed native workspace modes")
    if browser.get("default_preview_identity",{}).get("implementation_sha256")!=preview["pbr_identity"]["implementation_sha256"]:
        raise ValueError("The browser preview predates its native qualification")
    for field,model,helper in (("coupled_pbr",robot["native_model_sha256"],"laundry_pbr_view.py"),("manual_coupled_pbr",manual["native_model_sha256"],"laundry_pbr_manual.py")):
        identity = browser[field]
        if identity.get("native_model_sha256")!=model or identity.get("artifact_manifest_sha256")!=release["artifact"]["manifest_sha256"]:
            raise ValueError("Browser detailed model identity differs from native qualification")
        for name in (helper,"native_pose.py","native_projection.py"):
            if identity["implementation_sha256"].get(name)!=hashes["src/roboscenario/"+name]:
                raise ValueError("Browser native observer source changed")
    assets = evidence["assets_browser"]
    from .laundry_assets import STOCK

    if assets.get("coupled_pbr") is not True or len(assets.get("assets",[]))!=21 or {a.get("id") for a in assets.get("assets",[])}!={row[0] for row in STOCK} or assets.get("fixtures")!=8 or not all(a.get("picked") is True and a.get("placed") is True for a in assets["assets"]) or assets.get("errors")!=[]:
        raise ValueError("Complete native asset interaction qualification is missing")
    required_ui = {"src/roboscenario/workspace-pbr.js","src/roboscenario/laundry-pbr-web.js","src/roboscenario/laundry-web.js","src/roboscenario/laundry-rover-web.js"}
    vendor = (ROOT/"runs/room-renderer/node_modules/three").resolve()
    if json.loads((vendor/"package.json").read_text())["version"]!="0.187.0":
        raise ValueError("The browser renderer package differs from qualification")
    for receipt in (browser,assets):
        loaded = receipt.get("renderer_source_sha256",{})
        if not required_ui.issubset(loaded):
            raise ValueError("The browser did not retain its actual loaded renderer sources")
        if sum(name.startswith("runs/room-renderer/node_modules/three/") for name in loaded)<6:
            raise ValueError("The browser renderer dependency trace is incomplete")
        for name,sha in loaded.items():
            target = (ROOT/name).resolve()
            if name in required_ui:
                expected = hashes[name]
            elif target.is_relative_to(vendor):
                expected = digest(target)
            else:
                raise ValueError("Unexpected renderer dependency path")
            if sha!=expected:
                raise ValueError("The browser renderer or dependency changed after qualification")
    return release


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError,ValueError,KeyError,TypeError):
        return False


def current_preview(release=None):
    release = release or verify()
    result = json.loads(checked(release["preview"]).read_text())
    result["pbr_identity"]["current"] = True
    return result
