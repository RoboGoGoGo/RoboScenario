import numpy as np
import pytest

from roboscenario.flex_grasp_geometry import TetrahedralSections


def test_oblique_tetrahedron_section_uses_deformed_vertices():
    vertices = np.array([[0, 0, 0], [2, 0, 0], [0, 1, 0], [0, 0, 1.0]])
    section = TetrahedralSections(vertices, [[0, 1, 2, 3]])
    assert np.allclose(section.intervals([0, 0.25, 0.25], [1, 0, 0]), [[0, 1]])
    assert np.allclose(section.intervals([0, 0.25, 0.25], [-1, 0, 0]), [[-1, 0]])
    assert section.intervals([0, 0.75, 0.75], [1, 0, 0]) == []
    # Stretching the observed volume changes the physical section.
    vertices[1, 0] = 4
    assert np.allclose(
        TetrahedralSections(vertices, [[0, 1, 2, 3]]).intervals([0, 0.25, 0.25], [1, 0, 0]),
        [[0, 2]],
    )
    assert np.allclose(section.intervals([0, 0.25, 0.25], [1, 0, 0]), [[0, 1]])


def test_disconnected_lobes_leave_the_gap_empty():
    tetra = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]])
    vertices = np.r_[tetra, tetra + [2, 0, 0]]
    sections = TetrahedralSections(vertices, [[0, 1, 2, 3], [4, 5, 6, 7]])
    assert np.allclose(sections.intervals([0, 0.1, 0.1], [1, 0, 0]), [[0, 0.8], [2, 2.8]])


def test_degenerate_section_is_rejected():
    with pytest.raises(ValueError, match="Degenerate"):
        TetrahedralSections(np.zeros((4, 3)), [[0, 1, 2, 3]])
