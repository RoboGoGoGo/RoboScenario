"""Portable deformable assets retain material dependencies without changing physics."""

import copy
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from roboscenario.deformable_asset_components import complete_deformable_assets
from roboscenario.scene_bundle import load_scene


def test_native_textile_asset_can_keep_its_material_independently():
    folder = Path(__file__).parents[1] / "runs/scene-packs/current-laundry-cad-v1"
    if not folder.is_dir():
        pytest.skip("requires the retained local laundry scene pack")
    scene = load_scene(folder)
    before_xml, before_portable = scene.xml, scene.portable_xml
    definition = next(row for row in scene.definitions if row["id"].endswith("/assets/towel_cream"))
    original_body = definition["data"]["physics"]["native_body_xml"]
    originals = {
        row["id"]: copy.deepcopy(row) for row in scene.definitions[1:] if row is not definition
    }
    assert complete_deformable_assets(scene) == [definition["id"]]
    assert scene.xml == before_xml and scene.portable_xml == before_portable
    assert definition["data"]["physics"]["native_body_xml"] == original_body
    assert {row["id"]: row for row in scene.definitions[1:] if row is not definition} == originals
    from robogogogo_sdk.scenarios import component_reference

    assert scene.definitions[0]["data"]["native"]["assets"] == [
        component_reference(row) for row in scene.definitions[1:]
    ]
    used = definition["data"]["visual"]["native_assets"]
    assert ET.fromstring(used["laundry_terry"]).tag == "material"
    textures = [
        ET.fromstring(value) for value in used.values() if ET.fromstring(value).tag == "texture"
    ]
    assert len(textures) == 1 and textures[0].get("file") in definition["resources"]
    completed = copy.deepcopy(definition)
    complete_deformable_assets(scene)
    assert completed == definition


def test_missing_deformable_material_is_rejected():
    scene = SimpleNamespace(
        portable_xml="<mujoco><asset/></mujoco>",
        resources={},
        definitions=[
            {},
            dict(
                id="towel",
                resources={},
                data=dict(
                    physics=dict(native_body_xml='<body><flexcomp material="missing"/></body>'),
                    visual=dict(native_assets={}),
                ),
            ),
        ],
    )
    with pytest.raises(ValueError, match="undefined resource"):
        complete_deformable_assets(scene)
