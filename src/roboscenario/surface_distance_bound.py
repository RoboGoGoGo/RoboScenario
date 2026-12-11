"""Conservative triangle-to-surface distance using the distance Lipschitz bound."""

import numpy as np


def triangle_surface_bound(triangles, distance, *, tolerance, max_depth=12, batch_size=1024):
    """Certify every triangle point or return an explicit unresolved/failed bound.

    ``distance`` must return true Euclidean distance to the target surface.
    A triangle lies in the ball around its centroid with radius equal to the
    farthest corner. Distance is 1-Lipschitz, so d(centroid)+radius bounds it.
    Midpoint subdivision tightens this without assuming smooth target geometry.
    """
    triangles = np.asarray(triangles, dtype=float)
    if triangles.ndim != 3 or triangles.shape[1:] != (3, 3) or not np.isfinite(triangles).all():
        raise ValueError("Choose finite 3D triangles.")
    if not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Choose a positive surface-distance tolerance.")
    maximum_certified = maximum_sampled = 0.0
    checked = 0
    queue = [(triangles, 0)]
    while queue:
        current, depth = queue.pop()
        for first in range(0, len(current), batch_size):
            block = current[first : first + batch_size]
            centers = block.mean(1)
            measured = np.asarray(distance(centers), dtype=float)
            if (
                measured.shape != (len(block),)
                or not np.isfinite(measured).all()
                or np.any(measured < 0)
            ):
                raise ValueError("The surface query must return finite nonnegative distances.")
            checked += len(block)
            maximum_sampled = max(maximum_sampled, float(measured.max(initial=0)))
            upper = measured + np.linalg.norm(block - centers[:, None, :], axis=2).max(1)
            accepted = upper <= tolerance
            maximum_certified = max(maximum_certified, float(upper[accepted].max(initial=0)))
            if np.any(measured > tolerance):
                return dict(
                    passed=False,
                    reason="measured-distance",
                    maximum_sampled_m=maximum_sampled,
                    checked_centroids=checked,
                )
            unresolved = block[~accepted]
            if not len(unresolved):
                continue
            if depth >= max_depth:
                return dict(
                    passed=False,
                    reason="unresolved-upper-bound",
                    maximum_sampled_m=maximum_sampled,
                    unresolved_upper_bound_m=float(upper[~accepted].max()),
                    checked_centroids=checked,
                )
            a, b, c = unresolved[:, 0], unresolved[:, 1], unresolved[:, 2]
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            refined = np.concatenate(
                [np.stack(t, axis=1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
            )
            queue.append((refined, depth + 1))
    return dict(
        passed=True,
        maximum_certified_m=maximum_certified,
        maximum_sampled_m=maximum_sampled,
        checked_centroids=checked,
    )
