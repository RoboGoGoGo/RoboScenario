"""Mount independently qualified native switch visual resources."""

import hashlib
import json
from pathlib import Path


def checked_resources(folder, *, room, artifact_sha256):
    folder = Path(folder).resolve()
    receipt = json.loads((folder / "qualification.json").read_text())
    if (receipt.get("passed") is not True or receipt.get("room") != room
        or receipt.get("artifact_manifest_sha256") != artifact_sha256
        or receipt.get("native_physics_fields_and_integration_state_unchanged") is not True
        or receipt.get("original_native_switch_function_used") is not True
        or receipt.get("generated_episodes") != 0 or receipt.get("recording") is not False):
        raise ValueError("Native switch visual qualification is incomplete")
    resources = receipt["resources_sha256"]
    if "switches.json" not in resources:
        raise ValueError("Missing native switch descriptor identity")
    for name, expected in resources.items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("A native switch visual resource changed")
    descriptor = json.loads((folder / "switches.json").read_text())
    if (descriptor.get("schema") != "roboscenario-native-switch-visuals-v1"
        or descriptor.get("room") != room
        or descriptor.get("artifact_manifest_sha256") != artifact_sha256
        or descriptor.get("manual_native_model_sha256") != receipt["manual_native_model_sha256"]
        or descriptor.get("robot_native_model_sha256") != receipt["robot_native_model_sha256"]
        or set(descriptor["switches"]) != set(receipt["switches"])
        or not descriptor["switches"]):
        raise ValueError("Native switch descriptor and qualification differ")
    overlay = descriptor.get("overlay")
    if overlay:
        if overlay["path"] not in resources or "overlay/scene.bin" not in resources:
            raise ValueError("Missing native switch overlay identities")
        validation = json.loads((folder / "overlay/khronos-validation.json").read_text())
        if validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Native switch overlay validation failed")
    return descriptor


def install_assets(app, checkout, folder, *, room, artifact_sha256):
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    checked_resources(folder, room=room, artifact_sha256=artifact_sha256)
    app.mount("/pbr/switch-assets/" + room, StaticFiles(directory=folder))
    for route, name in (("/pbr/native-switches.js", "workspace-native-switches.js"),
        ("/pbr/switch-addon.js", "native-switches-web.js")):
        if any(getattr(item, "path", None) == route for item in app.routes):
            continue

        def handler(source):
            def serve():
                return FileResponse(source, media_type="text/javascript")
            return serve

        app.add_api_route(route, handler(checkout / "src/roboscenario" / name), methods=["GET"])


def frontend_tags():
    return '<script src="/pbr/switch-addon.js" defer></script>'


def verify_browser_evidence(folder, receipt, *, checkout, room, artifact_sha256,
    scene_sha256, manual_model, robot_model):
    descriptor = checked_resources(folder, room=room, artifact_sha256=artifact_sha256)
    def digest(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if (descriptor["manual_native_model_sha256"] != manual_model
        or descriptor["robot_native_model_sha256"] != robot_model
        or descriptor["switch_implementation_sha256"] != digest(checkout / "src/roboscenario/domestic.py")
        or receipt.get("passed") is not True or receipt.get("room") != room
        or receipt.get("scene_sha256") != scene_sha256
        or receipt.get("native_model_sha256") != manual_model
        or receipt.get("artifact_manifest_sha256") != artifact_sha256
        or receipt.get("preview_defaults_and_manual_native_switch_buttons") is not True
        or receipt.get("controlled_same_pose_camera_framebuffer_changes") is not True
        or receipt.get("new_jobs") != 0 or receipt.get("recording") is not False
        or receipt.get("generated_episodes") != 0 or receipt.get("errors") != []):
        raise ValueError("Native switch browser scope or model changed")
    rows = receipt.get("rows", [])
    if len(rows) != len(descriptor["switches"]) or {r["key"] for r in rows} != set(descriptor["switches"]):
        raise ValueError("Incomplete native switch browser coverage")
    for row in rows:
        spec = descriptor["switches"][row["key"]]
        pixels, states = row["controlled_same_pose_framebuffer"], row["native_button_states"]
        if (pixels.get("identical_pose") is not True or pixels.get("same_native_camera") is not True
            or pixels["changed_pixels"] <= 20 or pixels["maximum_channel_difference"] <= 5
            or [s["on"] for s in states] != [True, False]
            or [s["light_visible"] for s in states] != [True, False]
            or any(s["native_model_sha256"] != manual_model for s in states)):
            raise ValueError("Switch did not visibly respond to native controls")
        for state in states:
            actual = {material["name"]: material for material in state["materials"]}
            if (state["mount_body_id"] != spec["light"]["visual_body_id"]
                or set(actual) != set(spec["materials"])):
                raise ValueError("Native switch materials or light mount changed")
            for name, values in spec["materials"].items():
                expected = values["on" if state["on"] else "off"]
                if (actual[name]["opacity"] != expected["rgba"][3]
                    or actual[name]["emission"] != expected["emission"]):
                    raise ValueError("Native material emission or opacity differs")
    sources = receipt.get("renderer_source_sha256", {})
    required = {"src/roboscenario/workspace-native-switches.js", "src/roboscenario/native-switches-web.js"}
    if not required.issubset(sources):
        raise ValueError("Missing native switch renderer source identities")
    for name, sha in sources.items():
        path = (checkout / name).resolve()
        if not path.is_relative_to(checkout.resolve()) or digest(path) != sha:
            raise ValueError("Native switch browser renderer changed")
    return descriptor
