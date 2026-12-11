"""Exact release gate for the full-detail, original-runtime living room."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = Path(__file__).with_name("assets")/"room_detail/living-pbr-current.json"
SOURCES = tuple("src/roboscenario/"+name for name in (
    "living_pbr_release.py", "living_pbr_view.py", "living_pbr_manual.py", "living_pbr_runtime.py",
    "living_pbr_web.py", "native_pose.py", "native_projection_331.py", "native_named_binding.py",
    "household_live.py", "household_live_actions.py", "mesh_live_grasp.py", "native_mesh_grasp.py",
    "household_mobile_navigation.py", "household_mobile_env.py", "household_cameras.py",
    "scanned_room_detail.py", "source_pillow_detail.py", "storage_scene.py", "domestic.py",
    "workspace-pbr.js", "workspace-native-bindings.js", "workspace-gpu-queue.js",
    "living-pbr-web.js", "laundry-web.js", "laundry-web.html", "laundry-rover-web.js",
    "native_switch_web.py", "workspace-native-switches.js", "native-switches-web.js")) + (
    "scripts/open-living-pbr.sh", "scripts/open-living-pbr-manual.sh")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def implementation_hashes():
    return {name:digest(ROOT/name) for name in SOURCES}


def checked(reference):
    path = (ROOT/reference["path"]).resolve()
    if not path.is_relative_to(ROOT) or digest(path) != reference["sha256"]:
        raise ValueError("Detailed living-room evidence changed")
    return path


def require(value, names, message):
    if not all(value.get(name) is True for name in names):
        raise ValueError(message)


def verify(scene_sha256=None, *, path=None):
    from .scanned_room_detail import verify_scanned_toy_assets
    from .source_pillow_detail import source_pillow_rover_profile_available
    from .storage_scene import LAYOUT, resolve_room, validate_live_layout, verify_source

    verify_scanned_toy_assets()
    verify_source()
    validate_live_layout("living-room", LAYOUT)
    if not source_pillow_rover_profile_available():
        raise ValueError("Original native source-pillow/toy qualification is unavailable")
    scene = resolve_room(toys="scanned", source_pillows=True, layout=LAYOUT)
    release = json.loads(Path(path or RELEASE).read_text())
    hashes = implementation_hashes()
    if (release.get("schema") != "roboscenario-living-pbr-release-v1"
        or release.get("native_backend") != "mujoco-3.3.1"
        or release.get("implementation_sha256") != hashes
        or release.get("scene_sha256") != scene.lock()["scene_sha256"]
        or scene_sha256 is not None and release["scene_sha256"] != scene_sha256
        or release.get("native_model_sha256") != "11e29b695fc334c34e79d1cacb02245dbc169bf33e081bc9686e5939b039c91e"
        or release.get("manual_native_model_sha256") != "88ec60dc4d3da759e5bfe6a659d9c46642a1f736ae7fee27f64f8903d74f81d8"):
        raise ValueError("Detailed living-room implementation or native model changed")
    for name in ("recording", "source_visual_decimation", "physical_material_calibrated",
        "asynchronous_wall_timing_trajectory_parity_qualified", "deformable_plush_qualified",
        "real_time_execution_qualified"):
        if release.get(name) is not False:
            raise ValueError("Detailed visuals do not grant new physical or timing capabilities")
    if release.get("generated_episodes") != 0:
        raise ValueError("Visual qualification does not generate episodes")
    artifact = (ROOT/release["artifact"]["path"]).resolve()
    if artifact != ROOT/"runs/native-pbr-living-architecture-tangent-v1/scene":
        raise ValueError("Served and qualified living-room artifacts differ")
    for name, target in (("manifest_sha256", artifact/"manifest.json"),
        ("qualification_sha256", artifact.parent/"qualification.json"),
        ("validation_sha256", artifact/"khronos-validation.json")):
        if digest(target) != release["artifact"][name]:
            raise ValueError("Detailed living-room artifact evidence changed")
    manifest = json.loads((artifact/"manifest.json").read_text())
    qualification = json.loads((artifact.parent/"qualification.json").read_text())
    validation = json.loads((artifact/"khronos-validation.json").read_text())
    require(qualification, ("passed", "imported_positions_normals_uv_bit_exact",
        "all_visible_native_geometry_included", "original_native_geometry_buffer_prefix_unchanged"),
        "Full source living-room geometry preservation is incomplete")
    if (qualification["native_model_sha256"] != release["native_model_sha256"]
        or qualification["scene_sha256"] != release["scene_sha256"]
        or qualification["imported_visual_triangles"] != 444855
        or manifest.get("source_visual_decimation") is not False or manifest.get("physics_changed") is not False
        or len(manifest["architectural_appearance"]["authored"]) != 8
        or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]):
        raise ValueError("Living-room native geometry, architecture or glTF checks differ")
    for name, expected in manifest["files_sha256"].items():
        target = (artifact/name).resolve()
        if not target.is_relative_to(artifact) or digest(target) != expected:
            raise ValueError("A full-detail living-room resource changed")
    names = {"robot_native", "manual_native", "browser", "assets_browser", "switch_browser", "grasp_browser"}
    if set(release["evidence"]) != names:
        raise ValueError("Require native observation, complete assets, switches and physical grasp evidence")
    evidence = {name:json.loads(checked(ref).read_text()) for name,ref in release["evidence"].items()}
    for name, row in evidence.items():
        model = release["manual_native_model_sha256"] if name in ("manual_native", "assets_browser", "switch_browser") else release["native_model_sha256"]
        identity = row.get("scene_sha256", row.get("current_scene_identity", {}).get("sha256"))
        if (row.get("passed") is not True or identity != release["scene_sha256"]
            or row.get("native_model_sha256") != model or row.get("recording") is not False
            or row.get("generated_episodes") != 0):
            raise ValueError("Living-room evidence names a different model or scope: "+name)
    native = evidence["robot_native"]
    require(native, ("native_camera_images_bit_exact_at_matched_sample",
        "body_poses_and_camera_frusta_match_same_native_sample", "native_control_and_grasp_methods_inherited_unchanged",
        "observer_preserves_executing_integration_state_and_solver_caches"),
        "Original native observation/control preservation is incomplete")
    if native.get("asynchronous_wall_timing_trajectory_parity_qualified") is not False:
        raise ValueError("Matched camera samples do not establish asynchronous trajectory parity")
    for name, sha in native["source_sha256"].items():
        if hashes.get("src/roboscenario/"+name) != sha:
            raise ValueError("Native living-room observer changed")
    manual = evidence["manual_native"]
    require(manual, ("complete_matched_integration_state_bit_exact", "executing_solver_caches_bit_exact",
        "fixture_and_scanned_toy_controls_compared", "actual_native_camera_projections_match",
        "preview_camera_requests_do_not_step_physics", "preview_time_qpos_qvel_and_act_bit_exact"),
        "Original native manual interactions or preview preservation is incomplete")
    if (manual["source_sha256"] != hashes["src/roboscenario/living_pbr_manual.py"]
        or manual["room_preview_cameras"] != 6 or manual["fixture_and_asset_preview_cameras"] != 31):
        raise ValueError("Living-room manual source/camera coverage differs")
    preview_path = checked(release["preview"])
    preview = json.loads(preview_path.read_text())
    if (digest(preview_path) != manual["preview_sha256"]
        or preview["pbr_identity"]["native_model_sha256"] != release["manual_native_model_sha256"]
        or preview["pbr_identity"]["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]):
        raise ValueError("Living-room preview identity differs")
    browser, assets, grasp = evidence["browser"], evidence["assets_browser"], evidence["grasp_browser"]
    require(browser, ("manual_robot_mode_exclusion", "phone_layout", "front_and_wrist",
        "external_scene_camera", "scene_orbit", "native_existing_grasp_choices_preserved"),
        "Living-room native browser controls/cameras are incomplete")
    if (browser["maximum_body_position_error_m"] >= 1e-12 or browser["maximum_body_quaternion_error"] >= 1e-12
        or browser["gpu_queue"]["maximum_in_flight"] != 1 or browser.get("new_jobs") != 0):
        raise ValueError("Native living-room pose or full-detail GPU queue check failed")
    from .domestic_model import ROOMS

    expected_assets = {row["id"] for row in ROOMS["living-room"]["props"]}
    if (len(assets["assets"]) != 17 or {row["id"] for row in assets["assets"]} != expected_assets
        or not all(row.get("picked") is True and row.get("placed") is True for row in assets["assets"])
        or assets.get("native_joint_fixtures") != 7 or assets.get("native_switches") != 2
        or assets.get("coupled_pbr") is not True or assets.get("new_jobs") != 0 or assets.get("errors") != []):
        raise ValueError("The complete living-room asset/fixture sweep is missing")
    for field, model in (("robot_identity",release["native_model_sha256"]),
        ("manual_identity",release["manual_native_model_sha256"]), ("preview_identity",release["manual_native_model_sha256"])):
        check_identity(browser[field], model, release, hashes)
    check_identity(assets["pbr_identity"], release["manual_native_model_sha256"], release, hashes)
    check_identity(grasp["pbr_identity"], release["native_model_sha256"], release, hashes)
    held, released = grasp["held"], grasp["released"]
    if (grasp.get("cancel") is not True or grasp.get("existing_grasp_choices") != ["toy-car", "toy-train", "robot-toy"]
        or held.get("grasped") is not True or held.get("lift_m",0) <= .15 or held.get("externally_supported") is not False
        or released.get("grasped") is not False or released.get("externally_supported") is not True
        or grasp.get("new_jobs") != 0 or grasp.get("errors") != []):
        raise ValueError("Native scanned-toy unsupported hold and release failed")
    required_ui = {"src/roboscenario/"+name for name in ("workspace-pbr.js", "workspace-native-bindings.js",
        "workspace-gpu-queue.js", "living-pbr-web.js", "laundry-web.js")}
    vendor = (ROOT/"runs/room-renderer/node_modules/three").resolve()
    if json.loads((vendor/"package.json").read_text())["version"] != "0.187.0":
        raise ValueError("Living-room renderer dependency version changed")
    for receipt in (browser, assets, grasp):
        loaded = receipt.get("renderer_source_sha256", {})
        if not required_ui.issubset(loaded) or sum(name.startswith("runs/room-renderer/node_modules/three/") for name in loaded) < 6:
            raise ValueError("Living-room renderer source trace is incomplete")
        for name, sha in loaded.items():
            target = (ROOT/name).resolve()
            if (name not in hashes and not target.is_relative_to(vendor)) or digest(target) != sha:
                raise ValueError("Living-room renderer source changed")
    from .native_switch_web import verify_browser_evidence

    folder = checked(release["switch_visuals"]).parent
    if folder != ROOT/"runs/living-native-switch-visuals-v2":
        raise ValueError("Served and qualified living-room switch resources differ")
    verify_browser_evidence(folder, evidence["switch_browser"], checkout=ROOT, room="living-room",
        artifact_sha256=release["artifact"]["manifest_sha256"], scene_sha256=release["scene_sha256"],
        manual_model=release["manual_native_model_sha256"], robot_model=release["native_model_sha256"])
    return release


def check_identity(identity, model, release, hashes):
    if identity["native_model_sha256"] != model or identity["artifact_manifest_sha256"] != release["artifact"]["manifest_sha256"]:
        raise ValueError("Living-room browser native/visual identity differs")
    for name, sha in identity["implementation_sha256"].items():
        if hashes.get("src/roboscenario/"+name) != sha:
            raise ValueError("Living-room browser observed an older native helper")


def available(scene_sha256=None):
    try:
        verify(scene_sha256)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def current_preview(release=None):
    release = release or verify()
    preview = json.loads(checked(release["preview"]).read_text())
    preview["pbr_identity"]["current"] = True
    return preview
