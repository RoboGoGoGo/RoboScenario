"""Oriented contact primitives preserve real appliance apertures."""

import copy
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario import cad_assembly, cad_contacts

ROOT = Path(__file__).parents[1]
WASHER = ROOT / "runs/asset-candidates/cad-washer-v2"


def test_legacy_asset_lock_is_unchanged_without_oriented_contacts():
    path = ROOT / "runs/asset-candidates/cad-nightstand-v2"
    assert cad_contacts.resolve_asset(path).lock() == cad_assembly.resolve_asset(path).lock()


def test_oriented_boxes_survive_native_xml_export():
    asset = cad_contacts.read_asset(WASHER)
    scene = cad_contacts.resolve_asset(WASHER)
    root = ET.fromstring(scene.xml)
    quats = [
        shape["quat"] for part in asset["parts"] for shape in part["collision"] if "quat" in shape
    ]
    assert len(quats) > 300
    geoms = root.findall(".//geom[@quat]")
    assert len(geoms) == len(quats)
    assert np.allclose(np.fromstring(geoms[1].get("quat"), sep=" "), quats[1])
    assert scene.provenance["contact_contract"] == cad_contacts.CONTRACT


@pytest.mark.parametrize("quat", [[0, 0, 0, 0], [1, 0, 0], [float("nan"), 0, 0, 1]])
def test_bad_oriented_contact_is_rejected(quat, monkeypatch):
    asset = copy.deepcopy(cad_contacts.read_asset(WASHER))
    shape = next(s for p in asset["parts"] for s in p["collision"] if "quat" in s)
    shape["quat"] = quat
    monkeypatch.setattr(cad_assembly, "read_asset", lambda _: asset)
    with pytest.raises(ValueError, match="unit-quaternion"):
        cad_contacts.read_asset(WASHER)


def test_open_appliance_has_clear_aperture_and_concave_drum_contact():
    import mujoco

    model = mujoco.MjModel.from_xml_string(cad_contacts.resolve_asset(WASHER).xml)
    data = mujoco.MjData(model)
    # Native rays ignore alpha-zero geoms. Reveal contact proxies only in this
    # diagnostic model so the query tests contacts rather than visual meshes.
    model.geom_rgba[model.geom_group==3,3] = 1
    joint = model.joint("washer-door_joint")
    group = np.array([0, 0, 0, 1, 0, 0], dtype=np.uint8)

    def ray(origin, direction):
        found = np.full(1, -1, dtype=np.int32)
        distance = mujoco.mj_ray(
            model,
            data,
            np.array(origin, dtype=float),
            np.array(direction, dtype=float),
            group,
            1,
            -1,
            found,
        )
        assert distance >= 0
        return distance, model.geom(int(found[0])).name

    mujoco.mj_forward(model, data)
    closed, name = ray([0, -0.8, 0.65], [0, 1, 0])
    assert "glass" in name
    data.qpos[int(joint.qposadr[0])] = joint.range[1]
    mujoco.mj_forward(model, data)
    opened, name = ray([0, -0.8, 0.65], [0, 1, 0])
    assert "rear-disc" in name and opened - closed > 0.6
    distance, name = ray([0.1, 0, 0.65], [0, 0, -1])
    assert "perforated-shell" in name and 0.23 < distance < 0.26
