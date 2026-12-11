"""Independent closed-source penetration queries with bounded temporary memory."""

import numpy as np


def maximum_source_penetration(mesh, points, *, batch_size=64):
    import trimesh

    if type(batch_size) is not int or not 1 <= batch_size <= 128:
        raise ValueError("Choose a bounded independent distance-query batch")
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume <= 0:
        raise ValueError("Independent penetration requires a closed outward-oriented source solid")
    points = np.asarray(points)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("Source-distance queries require finite XYZ points")
    # A point outside a closed solid's exact bounding box cannot penetrate it.
    # This excludes remote spout queries without changing contact geometry.
    lower, upper = mesh.bounds
    candidates = points[((points >= lower - 1e-12) & (points <= upper + 1e-12)).all(axis=1)]
    peak = 0.0
    for first in range(0, len(candidates), batch_size):
        distance = trimesh.proximity.signed_distance(mesh, candidates[first : first + batch_size])
        if not np.isfinite(distance).all():
            raise ValueError("Independent source-distance audit returned nonfinite values")
        peak = max(peak, float(distance.max()))
    return peak
