from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from roboscenario.cad_contact_urdf import cad_contact_urdf, contact_rotation, contact_rpy
from roboscenario.cad_urdf import source_mesh_urdf


@pytest.fixture
def sink():
    folder = Path(__file__).parents[1] / "runs/asset-candidates/cad-utility-sink-v2"
    if not folder.is_dir():
        pytest.skip("requires checked CAD sink")
    return folder


def test_visuals_inertias_and_joints_are_exactly_preserved(sink):
    options = dict(
        efforts={"sink-door": 14.0, "sink-tap": 1.2}, speeds={"sink-door": 0.5, "sink-tap": 0.8}
    )
    original, _ = source_mesh_urdf(sink, **options)
    changed, asset, recipe = cad_contact_urdf(
        sink, full_surface_parts=("sink-rounded-bowl", "sink-curved-spout"), **options
    )
    first, second = ET.fromstring(original), ET.fromstring(changed)
    for link in second.findall("link"):
        reference = first.find("link[@name='" + link.get("name") + "']")
        assert ET.tostring(link.find("inertial")) == ET.tostring(reference.find("inertial"))
        assert [ET.tostring(v) for v in link.findall("visual")] == [
            ET.tostring(v) for v in reference.findall("visual")
        ]
    assert [ET.tostring(j) for j in first.findall("joint")] == [
        ET.tostring(j) for j in second.findall("joint")
    ]
    assert len(second.findall("./link/collision/geometry/mesh")) == 2
    assert recipe["full_surface_triangles"] == 1560 + 32256
    assert recipe["visual_meshes_unchanged"] and not recipe["native_backend_qualified"]
    resources = {
        Path(m.get("filename")).name: Path(m.get("filename")).read_bytes()
        for m in second.findall("./link/collision/geometry/mesh")
    }
    model = mujoco.MjModel.from_xml_string(changed, assets=resources)
    assert model.nq == 2
    for link in asset["links"][1:]:
        body = model.body(link["name"])
        assert body.mass[0] == pytest.approx(link["mass_kg"], rel=1e-12)
        np.testing.assert_allclose(body.ipos, link["center_of_mass_m"], atol=1e-14)
        rotation = np.empty(9)
        mujoco.mju_quat2Mat(rotation, body.iquat)
        rotation = rotation.reshape(3, 3)
        np.testing.assert_allclose(
            rotation @ np.diag(body.inertia) @ rotation.T, link["inertia_kg_m2"], atol=1e-12
        )


@pytest.mark.parametrize("axis", [[1, 0, 0], [0, 0, -1], [0, 0.6, 0.8]])
def test_cylinder_orientation_preserves_declared_cad_axis(axis):
    rotation = contact_rotation(dict(type="cylinder", axis=axis))
    np.testing.assert_allclose(rotation.apply([0, 0, 1]), axis, atol=1e-14)
    np.testing.assert_allclose(
        Rotation.from_euler("xyz", contact_rpy(dict(type="cylinder", axis=axis))).apply([0, 0, 1]),
        axis,
        atol=1e-14,
    )


@pytest.mark.parametrize("angles", [[0.3, np.pi / 2, -0.8], [0.3, -np.pi / 2, 0.8], [1, 0.2, -2]])
def test_canonical_box_angles_preserve_full_cad_orientation(angles):
    rotation = Rotation.from_euler("xyz", angles)
    shape = dict(type="box", quat=rotation.as_quat(scalar_first=True))
    np.testing.assert_allclose(
        Rotation.from_euler("xyz", contact_rpy(shape)).as_matrix(), rotation.as_matrix(), atol=1e-14
    )
