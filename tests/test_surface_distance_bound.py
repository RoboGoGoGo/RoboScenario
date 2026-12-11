import numpy as np

from roboscenario.surface_distance_bound import triangle_surface_bound


def test_bound_covers_triangle_interiors_using_recursive_subdivision():
    triangles = np.array([[[0, 0, 0.001], [0.02, 0, 0.001], [0, 0.02, 0.001]]])
    value = triangle_surface_bound(triangles, lambda p: abs(p[:, 2]), tolerance=0.002)
    assert value["passed"] and value["maximum_certified_m"] <= 0.002
    assert value["checked_centroids"] > 1


def test_bound_rejects_a_surface_gap_and_unresolved_sampling():
    triangles = np.array([[[0, 0, 0.003], [0.02, 0, 0.003], [0, 0.02, 0.003]]])
    value = triangle_surface_bound(triangles, lambda p: abs(p[:, 2]), tolerance=0.002)
    assert not value["passed"] and value["reason"] == "measured-distance"
    value = triangle_surface_bound(
        triangles, lambda p: np.zeros(len(p)), tolerance=0.001, max_depth=0
    )
    assert not value["passed"] and value["reason"] == "unresolved-upper-bound"
