"""Independent SI-unit evaluation of the pinned SPH continuum surface force."""

import numpy as np
from scipy.spatial import cKDTree


def initial_surface_force(positions, masses, *, rest_density, volume, support_radius,
                          kernel_norm, minimum_distance, minimum_normal, tension):
    """Evaluate the initial zero-velocity, wall-free force without native code.

    This reproduces the declared discretization for an implementation audit;
    matching it does not establish that the discretization models water well.
    """
    points = np.asarray(positions, dtype=float)
    masses = np.asarray(masses, dtype=float)
    pairs = cKDTree(points).query_pairs(support_radius, output_type="ndarray")
    i = np.concatenate((pairs[:, 0], pairs[:, 1]))
    j = np.concatenate((pairs[:, 1], pairs[:, 0]))
    offset = points[i] - points[j]
    distance = np.linalg.norm(offset, axis=1)
    q = distance / support_radius
    weight = np.where(q <= .5, 6*q**3-6*q**2+1, 2*(1-q)**3)*kernel_norm
    slope = np.where(q <= .5, 6*q*(3*q-2), -6*(1-q)**2)*kernel_norm
    gradient = slope[:, None]*offset/(distance*support_radius)[:, None]
    gradient[distance <= minimum_distance] = 0
    density = np.full(len(points), volume*kernel_norm)
    np.add.at(density, i, volume*weight)
    density *= rest_density
    normal = np.zeros_like(points)
    np.add.at(normal, i, volume*gradient)
    length = np.linalg.norm(normal, axis=1)
    unit = np.divide(normal, length[:, None], out=np.zeros_like(normal), where=length[:, None] > 0)
    surface = (length[i] > minimum_normal) & (length[j] > minimum_normal)
    curvature_pair = -masses[j]/density[j]*np.einsum("ij,ij->i", unit[j]-unit[i], gradient)
    curvature_pair[~surface] = 0
    curvature = np.zeros(len(points))
    np.add.at(curvature, i, curvature_pair)
    acceleration = tension*curvature[:, None]/density[:, None]*normal
    return dict(density=density, normal=normal, curvature=curvature,
                acceleration=acceleration, surface=length > minimum_normal)
