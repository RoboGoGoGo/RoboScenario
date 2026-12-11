"""Independent native URDF import preserves CAD hinge frames and inertias."""

from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from roboscenario.cad_urdf import source_mesh_urdf


def test_full_source_urdf_preserves_cad_mass_inertia_and_valve_frame():
    mujoco = pytest.importorskip("mujoco")
    folder = Path(__file__).parents[1] / "runs/asset-candidates/cad-utility-sink-v2"
    if not folder.is_dir():
        pytest.skip("requires the checked local CAD sink")
    xml, asset = source_mesh_urdf(
        folder,
        efforts={"sink-door": 14.0, "sink-tap": 1.2},
        speeds={"sink-door": 0.5, "sink-tap": 0.8},
    )
    root = ET.fromstring(xml)
    assert (
        len(root.findall("./link/visual"))
        == len(root.findall("./link/collision"))
        == len(asset["parts"])
    )
    assert all(
        mesh.get("scale") == "1 1 1" for mesh in root.findall("./link/collision/geometry/mesh")
    )
    # MuJoCo's URDF importer strips mesh directories by default. Supply the
    # exact verified source bytes through its native virtual filesystem.
    resources = {
        Path(mesh.get("filename")).name: Path(mesh.get("filename")).read_bytes()
        for mesh in root.findall("./link/collision/geometry/mesh")
    }
    model = mujoco.MjModel.from_xml_string(xml, assets=resources)
    assert model.nq == 2
    for entry in asset["links"]:
        if entry["parent"] is None:
            continue
        body = model.body(entry["name"])
        assert float(body.mass[0]) == pytest.approx(entry["mass_kg"], rel=1e-12)
        np.testing.assert_allclose(body.ipos, entry["center_of_mass_m"], atol=1e-14)
        rotation = np.empty(9)
        mujoco.mju_quat2Mat(rotation, body.iquat)
        rotation = rotation.reshape(3, 3)
        np.testing.assert_allclose(
            rotation @ np.diag(body.inertia) @ rotation.T, entry["inertia_kg_m2"], atol=1e-12
        )
        joint = model.joint(entry["name"] + "_joint")
        np.testing.assert_allclose(joint.axis, entry["joint"]["axis"], atol=1e-14)
        np.testing.assert_allclose(joint.range, entry["joint"]["range"], atol=1e-14)
    valve = root.find("./joint[@name='sink-tap_joint']")
    assert float(valve.find("limit").get("effort")) == 1.2
    np.testing.assert_allclose(
        np.fromstring(valve.find("origin").get("xyz"), sep=" "), [0.19, 0.29, 1.12]
    )
