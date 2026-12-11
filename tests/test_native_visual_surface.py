import mujoco
import numpy as np
import pytest

from roboscenario.native_visual_surface import primitive_surface


@pytest.mark.parametrize("kind,size,extents", [
    (mujoco.mjtGeom.mjGEOM_BOX, [0.2,0.1,0.3], [0.4,0.2,0.6]),
    (mujoco.mjtGeom.mjGEOM_SPHERE, [0.1,0,0], [0.2,0.2,0.2]),
    (mujoco.mjtGeom.mjGEOM_ELLIPSOID, [0.2,0.1,0.3], [0.4,0.2,0.6]),
    (mujoco.mjtGeom.mjGEOM_CYLINDER, [0.05,0.2,0], [0.1,0.1,0.4]),
    (mujoco.mjtGeom.mjGEOM_CAPSULE, [0.01,0.2,0], [0.02,0.02,0.42]),
    (mujoco.mjtGeom.mjGEOM_CAPSULE, [0.0005,0.02,0], [0.001,0.001,0.041]),
    (mujoco.mjtGeom.mjGEOM_CYLINDER, [0.0005,0.1,0], [0.001,0.001,0.2]),
])
def test_analytic_surface_extent_center_and_outward_normals(kind, size, extents):
    p, normals, uv = primitive_surface(kind, size)
    np.testing.assert_allclose(p.max(0)-p.min(0), extents, atol=0.0002)
    np.testing.assert_allclose((p.max(0)+p.min(0))/2, 0, atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1, atol=1e-10)
    assert len(p) % 3 == 0 and uv.shape == (len(p), 2)
    face = p.reshape(-1, 3, 3)
    geometric_normal = np.cross(face[:, 1]-face[:, 0], face[:, 2]-face[:, 0])
    assert np.einsum("ij,ij->i", geometric_normal, normals.reshape(-1, 3, 3).mean(1)).min() >= -1e-14
