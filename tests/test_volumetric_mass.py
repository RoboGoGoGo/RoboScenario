import numpy as np
import pytest

from roboscenario.tetra_refinement import refine_tetrahedra
from roboscenario.volumetric_mass import configure_native_volume_mass, volume_lumped_masses


def test_refinement_preserves_uniform_density_mass_and_center_of_mass():
    nodes = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float)
    elements = np.array([[0, 1, 2, 3]])
    refined = refine_tetrahedra(
        nodes, elements, minimum=[-0.1] * 3, maximum=[1.1] * 3, edge_limit=0.4
    )
    original = volume_lumped_masses(nodes, elements, 0.24)
    masses = volume_lumped_masses(refined.nodes, refined.elements, 0.24)
    np.testing.assert_allclose(masses.sum(), original.sum(), rtol=0, atol=1e-15)
    np.testing.assert_allclose(masses @ refined.nodes, original @ nodes, rtol=0, atol=1e-15)
    assert np.ptp(masses) > 0  # Equal mass per refined vertex would move the COM.


def test_native_mass_configuration_preserves_robot_and_state_and_requires_time_zero(tmp_path):
    mujoco = pytest.importorskip("mujoco")
    model = mujoco.MjModel.from_xml_string("""<mujoco><worldbody>
      <body name="robot" pos="2 0 0"><joint/><geom type="box" size=".1 .2 .3" mass="2"/></body>
      <flexcomp name="solid" type="direct" dim="3" dof="full" point="0 0 1  1 0 1  0 1 1  0 0 2  0 0 0" element="0 1 2 3  0 2 1 4" mass=".24"/>
      </worldbody></mujoco>""")
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    robot = model.body("robot").id
    before = model.body_mass[robot], model.body_inertia[robot].copy()
    nodes = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1], [0, 0, 2], [0, 0, 0]], dtype=float)
    cells = np.array([[0, 1, 2, 3], [0, 2, 1, 4]])
    receipt = configure_native_volume_mass(model, data, nodes, cells, 0.24)
    np.testing.assert_allclose(
        model.body_mass[model.flex_vertbodyid], [0.06, 0.06, 0.06, 0.03, 0.03], rtol=0, atol=1e-15
    )
    assert receipt["mass_kg"] == pytest.approx(0.24)
    assert model.body_mass[robot] == before[0]
    np.testing.assert_array_equal(model.body_inertia[robot], before[1])
    path = tmp_path / "volume.xml"
    mujoco.mj_saveLastXML(str(path), model)
    restored = mujoco.MjModel.from_xml_path(str(path))
    np.testing.assert_allclose(restored.body_mass, model.body_mass, rtol=0, atol=1e-15)
    data.time = 0.001
    with pytest.raises(ValueError, match="before any native step"):
        configure_native_volume_mass(model, data, nodes, cells, 0.24)
