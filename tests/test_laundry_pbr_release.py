import json

import pytest

from roboscenario import laundry_pbr_release as gate
from roboscenario.laundry_assets import STOCK


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "RELEASE", tmp_path / "current.json")
    parent, tmp_manual = tmp_path / "parent.json", tmp_path / "manual.json"
    parent.write_text("optics")
    tmp_manual.write_text("manual")
    monkeypatch.setattr(gate.rover_optics_release, "RELEASE", parent)
    monkeypatch.setattr(gate.laundry_latched_release, "RELEASE", tmp_manual)
    monkeypatch.setattr(
        gate.rover_optics_release,
        "verify",
        lambda scene_sha256=None: dict(
            scene_sha256="scene", native_model_sha256="rover", parent_native_model_sha256="base"
        ),
    )
    monkeypatch.setattr(
        gate.laundry_latched_release,
        "verify",
        lambda: dict(scene_sha256="scene", native_model_sha256="manual"),
    )
    for name in gate.SOURCES:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(name)
    hashes = gate.implementation_hashes()
    artifact = tmp_path / "artifact/scene"
    artifact.mkdir(parents=True)
    (artifact / "scene.bin").write_bytes(b"native geometry")
    manifest = dict(
        source_visual_decimation=False,
        physics_changed=False,
        architectural_appearance=dict(geometry_positions_normals_unchanged=True),
        cad_finishes=dict(geometry_and_uv_unchanged=True),
        files_sha256={"scene.bin": gate.digest(artifact / "scene.bin")},
    )
    (artifact / "manifest.json").write_text(json.dumps(manifest))
    q = dict(
        passed=True,
        native_model_sha256="base",
        scene_sha256="scene",
        imported_visual_triangles=1997955,
        imported_positions_normals_uv_bit_exact=True,
        all_visible_native_geometry_included=True,
        original_native_geometry_buffer_prefix_unchanged=True,
    )
    (artifact.parent / "qualification.json").write_text(json.dumps(q))
    (artifact / "khronos-validation.json").write_text(
        json.dumps(dict(issues=dict(numErrors=0, numWarnings=0)))
    )
    manifest_sha = gate.digest(artifact / "manifest.json")

    def identity(model, helper):
        return dict(
            native_model_sha256=model,
            artifact_manifest_sha256=manifest_sha,
            implementation_sha256={
                name: hashes["src/roboscenario/" + name]
                for name in (helper, "native_pose.py", "native_projection.py")
            },
            current=False,
        )

    preview = tmp_path / "preview.json"
    preview.write_text(json.dumps(dict(pbr_identity=identity("manual", "laundry_pbr_manual.py"))))
    ui = ("workspace-pbr.js", "laundry-pbr-web.js", "laundry-web.js", "laundry-rover-web.js")
    loaded = {"src/roboscenario/" + name: hashes["src/roboscenario/" + name] for name in ui}
    for name in (
        "build/three.module.js",
        "build/three.core.js",
        "examples/jsm/loaders/GLTFLoader.js",
        "examples/jsm/environments/RoomEnvironment.js",
        "examples/jsm/utils/BufferGeometryUtils.js",
        "examples/jsm/libs/mikktspace.module.js",
    ):
        key = "runs/room-renderer/node_modules/three/" + name
        p = tmp_path / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(name)
        loaded[key] = gate.digest(p)
    (tmp_path / "runs/room-renderer/node_modules/three/package.json").write_text(
        json.dumps(dict(version="0.187.0"))
    )
    common = dict(passed=True, scene_sha256="scene", recording=False, generated_episodes=0)
    receipts = dict(
        robot_native=dict(
            common,
            native_model_sha256="rover",
            complete_matched_integration_state_bit_exact=True,
            executing_solver_caches_bit_exact=True,
            original_native_camera_images_bit_exact=True,
            actual_native_fixed_and_orbit_projections_match=True,
            rows=[{}] * 10,
            pbr_identity=identity("rover", "laundry_pbr_view.py"),
            source_sha256={
                n: hashes["src/roboscenario/" + n]
                for n in ("laundry_pbr_view.py", "native_pose.py", "native_projection.py")
            },
        ),
        manual_native=dict(
            common,
            native_model_sha256="manual",
            source_sha256=hashes["src/roboscenario/laundry_pbr_manual.py"],
            complete_matched_integration_state_bit_exact=True,
            executing_solver_caches_bit_exact=True,
            rigid_and_native_towel_controls_compared=True,
            actual_native_camera_projections_match=True,
            preview_camera_requests_do_not_step_physics=True,
            room_preview_cameras=6,
            fixture_and_asset_preview_cameras=32,
            rows=[{}] * 17,
            preview_sha256=gate.digest(preview),
        ),
        browser=dict(
            common,
            native_model_sha256="rover",
            native_control_cycle_completed=True,
            manual_robot_mode_exclusion=True,
            default_preview_coupled_pbr=True,
            default_preview_identity=identity("manual", "laundry_pbr_manual.py"),
            manual_coupled_pbr=identity("manual", "laundry_pbr_manual.py"),
            coupled_pbr=identity("rover", "laundry_pbr_view.py"),
            new_jobs=0,
            renderer_source_sha256=loaded,
        ),
        assets_browser=dict(
            common,
            native_model_sha256="manual",
            coupled_pbr=True,
            assets=[dict(id=row[0], picked=True, placed=True) for row in STOCK],
            fixtures=8,
            errors=[],
            renderer_source_sha256=loaded,
        ),
    )
    evidence = {}
    for name, receipt in receipts.items():
        p = tmp_path / (name + ".json")
        p.write_text(json.dumps(receipt))
        evidence[name] = dict(path=p.name, sha256=gate.digest(p))
    release = dict(
        schema="roboscenario-laundry-pbr-release-v1",
        native_backend="mujoco-4.1.0",
        implementation_sha256=hashes,
        parent_optical_release_sha256=gate.digest(parent),
        parent_manual_release_sha256=gate.digest(tmp_manual),
        scene_sha256="scene",
        native_model_sha256="rover",
        manual_native_model_sha256="manual",
        recording=False,
        generated_episodes=0,
        robot_grasp_qualified=False,
        physical_material_calibrated=False,
        source_visual_decimation=False,
        evidence=evidence,
        preview=dict(path=preview.name, sha256=gate.digest(preview)),
        artifact=dict(
            path="artifact/scene",
            manifest_sha256=manifest_sha,
            qualification_sha256=gate.digest(artifact.parent / "qualification.json"),
            validation_sha256=gate.digest(artifact / "khronos-validation.json"),
        ),
    )
    gate.RELEASE.write_text(json.dumps(release))
    return tmp_path, release


def test_matching_release_and_current_preview(candidate):
    assert gate.available("scene")
    assert gate.current_preview()["pbr_identity"]["current"] is True


@pytest.mark.parametrize(
    "name,field,value",
    [
        ("robot_native", "complete_matched_integration_state_bit_exact", False),
        ("robot_native", "source_sha256", {}),
        ("manual_native", "preview_camera_requests_do_not_step_physics", False),
        ("manual_native", "rigid_and_native_towel_controls_compared", False),
        ("browser", "manual_coupled_pbr", None),
        ("browser", "renderer_source_sha256", {}),
        ("assets_browser", "assets", []),
        ("assets_browser", "recording", True),
    ],
)
def test_rehashed_insufficient_evidence_cannot_activate(candidate, name, field, value):
    root, release = candidate
    p = root / (name + ".json")
    receipt = json.loads(p.read_text())
    receipt[field] = value
    p.write_text(json.dumps(receipt))
    release["evidence"][name]["sha256"] = gate.digest(p)
    gate.RELEASE.write_text(json.dumps(release))
    assert not gate.available("scene")


@pytest.mark.parametrize(
    "path",
    [
        "artifact/scene/scene.bin",
        "preview.json",
        "src/roboscenario/workspace-pbr.js",
        "runs/room-renderer/node_modules/three/build/three.core.js",
    ],
)
def test_asset_preview_ui_or_vendor_drift_disables_release(candidate, path):
    root, _ = candidate
    assert gate.available()
    (root / path).write_text("changed")
    assert not gate.available()
