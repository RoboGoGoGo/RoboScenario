"""CAD units and physical properties survive composition without CAD dependencies."""

import copy
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario import cad_assembly, cad_room, storage_scene


@pytest.fixture
def asset():
    if not (cad_room.FOLDER / "manifest.json").is_file():
        pytest.skip("Local CAD candidate is not installed")
    return cad_assembly.read_asset(cad_room.FOLDER)


def test_uniform_scale_preserves_density_and_scales_slide_travel(asset):
    root = ET.fromstring("<mujoco><compiler angle='radian'/><asset/><worldbody/></mujoco>")
    cad_assembly.attach_assembly(root, cad_room.FOLDER, scale=0.5)
    for link in asset["links"]:
        body = root.find(".//body[@name='" + link["name"] + "']")
        inertia = body.find("inertial")
        assert float(inertia.get("mass")) == pytest.approx(link["mass_kg"] / 8)
        assert np.allclose(
            np.fromstring(inertia.get("pos"), sep=" "), np.array(link["center_of_mass_m"]) / 2
        )
        matrix = np.array(link["inertia_kg_m2"]) / 32
        assert np.allclose(
            np.fromstring(inertia.get("fullinertia"), sep=" "),
            matrix[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]],
        )
        if link["joint"]:
            assert np.allclose(
                np.fromstring(body.find("joint").get("range"), sep=" "),
                np.array(link["joint"]["range"]) / 2,
            )


@pytest.mark.parametrize("problem", ["units", "inertia", "axis", "parent"])
def test_invalid_physical_contract_is_rejected(asset, monkeypatch, problem):
    invalid = copy.deepcopy(asset)
    if problem == "units":
        invalid["units"] = "mm"
    elif problem == "inertia":
        invalid["links"][1]["inertia_kg_m2"][0][0] = -1
    elif problem == "axis":
        invalid["links"][1]["joint"]["axis"] = [0, -2, 0]
    else:
        invalid["links"][1]["parent"] = "missing"
    monkeypatch.setattr(cad_assembly, "verify_manifest", lambda _: invalid)
    with pytest.raises(ValueError):
        cad_assembly.read_asset(cad_room.FOLDER)


def test_cad_profile_preserves_existing_room_identity():
    previous = storage_scene.resolve_room("bedroom", layout="rover")
    current = cad_room.resolve_room("bedroom", layout="rover")
    assert current.lock() == previous.lock()
    assert current.xml == previous.xml


def test_missing_native_qualification_hides_cad_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(cad_room, "CHECK", tmp_path)
    assert not cad_room.available()
    assert cad_room.LAYOUT not in [v["id"] for v in cad_room.layout_choices("bedroom")]
    with pytest.raises(ValueError, match="unavailable"):
        cad_room.validate_live_layout("bedroom", cad_room.LAYOUT)
