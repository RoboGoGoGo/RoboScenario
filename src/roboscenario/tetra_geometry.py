"""Vectorized signed tetrahedral volume numerators in double precision."""

import numpy as np


def signed_tet_determinants(tetrahedra):
    points = np.asarray(tetrahedra, dtype=np.float64)
    edges = points[:, :3] - points[:, 3, None]
    return np.einsum("ij,ij->i", edges[:, 0], np.cross(edges[:, 1], edges[:, 2]))
