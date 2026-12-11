import numpy as np
import pytest

from roboscenario.mesh_penetration import maximum_source_penetration

trimesh = pytest.importorskip("trimesh")


def test_batched_query_matches_complete_signed_distance_without_changing_source():
    pytest.importorskip("rtree", reason="requires the optional geometry-analysis runtime")
    mesh = trimesh.creation.icosphere(subdivisions=2, radius=0.4)
    points = np.random.default_rng(37).uniform(-0.7, 0.7, (200, 3))
    points = np.vstack([points, [[0, 0, 0], [20, -10, 2]]])
    expected = max(0, float(trimesh.proximity.signed_distance(mesh, points).max()))
    vertices, faces = mesh.vertices.copy(), mesh.faces.copy()
    for batch_size in (1, 7, 64, 128):
        assert maximum_source_penetration(mesh, points, batch_size=batch_size) == pytest.approx(
            expected, abs=1e-14
        )
    np.testing.assert_array_equal(mesh.vertices, vertices)
    np.testing.assert_array_equal(mesh.faces, faces)
    assert maximum_source_penetration(mesh, np.array([[20, -10, 2]])) == 0


def test_open_or_inward_source_is_rejected():
    mesh = trimesh.creation.box()
    mesh.invert()
    with pytest.raises(ValueError, match="outward"):
        maximum_source_penetration(mesh, [[0, 0, 0]])
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    with pytest.raises(ValueError, match="closed"):
        maximum_source_penetration(mesh, [[0, 0, 0]])
