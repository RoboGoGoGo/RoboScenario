import numpy as np

from roboscenario.tetra_geometry import signed_tet_determinants


def test_signed_volume_detects_inversion_and_flattening_in_world_coordinates():
    base = np.array([[1., 0, 0], [0, 1, 0], [0, 0, 1], [0, 0, 0]])
    variants = np.stack((base, base[[1, 0, 2, 3]], base * [1, 1, 0], base * [2, 3, 4]))
    variants += [7., -2., .85]
    np.testing.assert_allclose(signed_tet_determinants(variants), [1, -1, 0, 24], rtol=0, atol=1e-13)


def test_small_translated_elastic_cells_match_independent_lu_determinants():
    rng = np.random.default_rng(37)
    points = rng.normal(size=(1000, 4, 3)) * .015 + [0, 0, .9]
    reference = np.linalg.det(np.transpose(points[:, :3] - points[:, 3, None], (0, 2, 1)))
    result = signed_tet_determinants(points)
    np.testing.assert_allclose(result, reference, rtol=2e-12, atol=1e-18)
    np.testing.assert_array_equal(result > 0, reference > 0)
