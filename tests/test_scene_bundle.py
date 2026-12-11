"""Native geometry identity, portable assets, and source/profile drift checks."""

import hashlib
import json
import sys
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario.scene_bundle import compile_native_scene, load_scene, verify_manifest


def cube_scene(folder):
    folder.mkdir()
    mesh = folder / "cube.obj"
    mesh.write_text(
        "v 0 0 0\nv .05 0 0\nv 0 .05 0\nv 0 0 .05\nf 1 3 2\nf 1 2 4\nf 2 3 4\nf 3 1 4\n"
    )
    source_map = folder / "roughness.bin"
    source_map.write_bytes(b"additional original material map")
    xml = f'''<mujoco><compiler angle="radian"/><option timestep=".002"/>
      <default><geom friction=".6 .01 .001"/></default>
      <asset><mesh name="cube" file="{mesh}"/></asset>
      <worldbody><geom name="floor" type="plane" size="2 2 .1"/>
        <body name="box" pos=".2 .3 .5"><freejoint name="box_free"/>
          <geom name="solid" type="mesh" mesh="cube" mass=".24"/>
          <body name="lid" pos="0 0 .05"><joint name="hinge" range="0 1"/>
            <geom type="box" size=".03 .03 .005" mass=".02"/></body>
        </body>
      </worldbody></mujoco>'''
    return compile_native_scene(
        xml,
        identity="example/scene",
        name="Example",
        profile={"room": "example"},
        extra_resources=[source_map],
    )


def test_pack_relocates_without_original_resources_or_simulator_import(tmp_path):
    before = set(sys.modules)
    scene = cube_scene(tmp_path / "original")
    lock = scene.lock()
    output = scene.export(tmp_path / "export")
    # Moving an exported pack is a real path change, with the source absent.
    moved = tmp_path / "another-location"
    output.rename(moved)
    for p in (tmp_path / "original").iterdir():
        p.unlink()
    (tmp_path / "original").rmdir()
    loaded = load_scene(moved, expected_lock=lock)
    assert loaded.lock() == lock
    assert str(tmp_path / "original") not in json.dumps(lock)
    assert len(loaded.resources) == 2
    assert not (set(sys.modules) - before) & {"mujoco", "robosuite", "sapien", "genesis"}
    assert {p.read_bytes() for p in loaded.paths.values()} >= {b"additional original material map"}


def test_assets_use_existing_registry_and_keep_articulated_children(tmp_path):
    from roboscenario.platform import Registry

    scene = cube_scene(tmp_path / "original")
    registry = Registry([scene.provider()])
    environment = scene.definitions[0]
    references = environment["data"]["native"]["assets"]
    assert len(references) == 1
    asset = registry.get(references[0])
    body = ET.fromstring(asset["data"]["physics"]["native_body_xml"])
    assert body.find("body[@name='lid']/joint").get("name") == "hinge"
    assert "pos" not in body.attrib
    assert environment["data"]["native"]["placements"][0]["pose"]["pos"] == ".2 .3 .5"
    assert asset["capabilities"] == []
    assert asset["data"]["physics"]["native_defaults_xml"]


def test_changed_geometry_profile_and_resource_bytes_cannot_reuse_lock(tmp_path):
    scene = cube_scene(tmp_path / "original")
    lock = scene.lock()
    other = compile_native_scene(
        scene.xml.replace('mass=".24"', 'mass=".28"'),
        identity="example/scene",
        name="Example",
        profile=scene.profile,
    )
    with pytest.raises(ValueError, match="identity changed"):
        other.verify(lock)
    scene.profile["room"] = "different"
    with pytest.raises(ValueError, match="identity changed"):
        scene.verify(lock)
    scene.profile["room"] = "example"
    next(iter(scene.paths.values())).write_bytes(b"changed mesh bytes")
    with pytest.raises(ValueError, match="bytes changed"):
        scene.verify()


def test_prepared_manifest_checks_maps_and_rejects_unverified_references(tmp_path):
    (tmp_path / "mesh.obj").write_text("mesh")
    (tmp_path / "normal.png").write_bytes(b"normal map")

    def sha(p):
        return hashlib.sha256((tmp_path / p).read_bytes()).hexdigest()

    value = dict(
        files={p: sha(p) for p in ("mesh.obj", "normal.png")},
        parts=[dict(mesh="mesh.obj", normal_texture="normal.png")],
        collision_meshes=["mesh.obj"],
    )
    (tmp_path / "manifest.json").write_text(json.dumps(value))
    verify_manifest(tmp_path)
    (tmp_path / "normal.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_manifest(tmp_path)
    value["parts"][0]["texture"] = "undeclared.png"
    value["files"]["normal.png"] = sha("normal.png")
    (tmp_path / "manifest.json").write_text(json.dumps(value))
    with pytest.raises(ValueError, match="absent"):
        verify_manifest(tmp_path)


def test_bundle_rejects_escaping_resource_and_includes(tmp_path):
    scene = cube_scene(tmp_path / "original")
    output = scene.export(tmp_path / "export")
    saved = json.loads((output / "scene.json").read_text())
    saved["lock"]["resources"]["../outside"] = dict(sha256="0" * 64, bytes=0)
    (output / "scene.json").write_text(json.dumps(saved))
    with pytest.raises(ValueError, match="relative paths"):
        load_scene(output)
    with pytest.raises(ValueError, match="includes"):
        compile_native_scene(
            '<mujoco><include file="outside.xml"/></mujoco>',
            identity="example/scene",
            name="Example",
            profile={"room": "example"},
        )


def test_native_model_and_dynamics_survive_portable_export(tmp_path):
    mj = pytest.importorskip("mujoco")
    scene = cube_scene(tmp_path / "original")
    original = mj.MjModel.from_xml_string(scene.xml)
    loaded = load_scene(scene.export(tmp_path / "portable"), expected_lock=scene.lock())
    candidate = mj.MjModel.from_xml_string(loaded.xml)
    for field in (
        "qpos0",
        "body_mass",
        "body_inertia",
        "body_ipos",
        "geom_friction",
        "geom_size",
        "jnt_range",
        "jnt_axis",
        "mesh_vert",
        "mesh_face",
    ):
        np.testing.assert_array_equal(getattr(original, field), getattr(candidate, field))
    a, b = mj.MjData(original), mj.MjData(candidate)
    for _ in range(100):
        mj.mj_step(original, a)
        mj.mj_step(candidate, b)
    np.testing.assert_array_equal(a.qpos, b.qpos)
    np.testing.assert_array_equal(a.qvel, b.qvel)
