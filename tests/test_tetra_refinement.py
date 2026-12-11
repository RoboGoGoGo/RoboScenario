from collections import Counter
from itertools import combinations

import numpy as np

from roboscenario.tetra_geometry import signed_tet_determinants
from roboscenario.tetra_refinement import refine_tetrahedra


def domain():
    nodes = np.array([[-1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 0, -1]], dtype=float)
    cells = np.array([[0, 1, 2, 3], [0, 2, 1, 4]])
    return nodes, cells


def test_edge_star_refinement_closes_shared_faces_outside_the_requested_region():
    nodes, cells = domain()
    old_nodes, old_cells = nodes.copy(), cells.copy()
    refined = refine_tetrahedra(
        nodes, cells, minimum=[-0.1, -0.1, 0.4], maximum=[0.1, 0.1, 0.8], edge_limit=1.9
    )
    assert len(refined.nodes) == 6 and len(refined.elements) == 4
    np.testing.assert_array_equal(refined.nodes[5], [0, 0, 0])
    # Both original tetrahedra share the split edge, although the second one
    # lies entirely outside the refinement box. Their internal faces match.
    faces = Counter(
        tuple(sorted(row[list(face)]))
        for row in refined.elements
        for face in combinations(range(4), 3)
    )
    assert max(faces.values()) == 2
    for face, count in faces.items():
        points = refined.nodes[list(face)]
        if np.all(points[:, 2] == 0):
            assert count == 2
    before = signed_tet_determinants(nodes[cells])
    after = signed_tet_determinants(refined.nodes[refined.elements])
    assert np.all(np.sign(after) == np.sign(before[0]))
    np.testing.assert_allclose(abs(after).sum(), abs(before).sum(), atol=1e-14, rtol=0)
    np.testing.assert_array_equal(nodes, old_nodes)
    np.testing.assert_array_equal(cells, old_cells)


def test_rebinding_preserves_affine_deformation_and_points_on_split_faces():
    nodes, cells = domain()
    refined = refine_tetrahedra(
        nodes, cells, minimum=[-2, -1, -2], maximum=[2, 2, 2], edge_limit=0.6
    )
    owners = np.array([0, 0, 1, 1, 0])
    weights = np.array(
        [[0.25] * 4, [0.1, 0.2, 0.3, 0.4], [0.25] * 4, [0.3, 0.2, 0.1, 0.4], [0.5, 0.5, 0, 0]]
    )
    points = np.einsum("ni,nij->nj", weights, nodes[cells[owners]])
    ids, rebound = refined.bind(points, owners)
    assert rebound.min() >= 0 and rebound.max() <= 1
    np.testing.assert_allclose(rebound.sum(1), 1, atol=1e-14)
    affine = np.array([[1.1, 0.1, -0.2], [0, 0.8, 0.05], [0.15, 0, 1.2]])
    shift = np.array([0.2, -0.1, 0.5])
    deformed = refined.nodes @ affine.T + shift
    np.testing.assert_allclose(
        np.einsum("ni,nij->nj", rebound, deformed[ids]),
        points @ affine.T + shift,
        atol=1e-12,
        rtol=0,
    )


def test_unselected_domain_keeps_topology_and_rest_coordinates_exact():
    nodes, cells = domain()
    refined = refine_tetrahedra(nodes, cells, minimum=[5, 5, 5], maximum=[6, 6, 6], edge_limit=0.1)
    np.testing.assert_array_equal(refined.nodes, nodes)
    np.testing.assert_array_equal(refined.elements, cells)
