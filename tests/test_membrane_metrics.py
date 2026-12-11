import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from roboscenario.membrane_metrics import MembraneMetrics


def test_rigid_motion_and_surface_normal_reversal_do_not_create_strain():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]])
    meter = MembraneMetrics(vertices, [[0, 1, 2]])
    rotation = Rotation.from_rotvec([0.2, 0.6, 2.9]).as_matrix()
    for positions in (vertices @ rotation.T + [1, 3, -2], vertices @ np.diag([1, -1, -1])):
        result = meter.measure(positions)
        assert result["minimum_principal_stretch"] == pytest.approx(1, abs=1e-14)
        assert result["minimum_area_ratio"] == pytest.approx(1, abs=1e-14)
        assert result["analytic_membrane_strain_energy_j"] < 1e-20


def test_known_affine_stretch_and_flattening_are_distinguished():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]])
    meter = MembraneMetrics(vertices, [[0, 1, 2]])
    result = meter.measure(vertices @ np.diag([1.1, 0.9, 1]))
    assert result["maximum_principal_stretch"] == pytest.approx(1.1)
    assert result["minimum_principal_stretch"] == pytest.approx(0.9)
    assert result["minimum_area_ratio"] == pytest.approx(0.99)
    assert result["analytic_membrane_strain_energy_j"] > 0
    flattened = meter.measure(vertices @ np.diag([1, 0, 1]))
    assert flattened["minimum_area_ratio"] == 0
