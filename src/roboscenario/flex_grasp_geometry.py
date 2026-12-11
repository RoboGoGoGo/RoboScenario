"""Read-only solid sections of observed native tetrahedra for grasp proposals.

These privileged geometry proposals establish neither force closure nor a
camera policy. Native collision and physical grasp checks remain necessary.
"""

import numpy as np


class TetrahedralSections:
    def __init__(self, vertices, elements):
        tetra = np.asarray(vertices, dtype=float)[np.asarray(elements, dtype=int)]
        if tetra.ndim != 3 or tetra.shape[1:] != (4, 3) or not np.isfinite(tetra).all():
            raise ValueError("Choose finite, observed tetrahedral geometry.")
        matrix = np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1))
        if np.any(abs(np.linalg.det(matrix)) < 1e-15):
            raise ValueError("Degenerate tetrahedra do not define reliable solid sections.")
        self.inverse = np.linalg.inv(matrix)
        self.origin = tetra[:, 3].copy()

    def intervals(self, point, direction):
        point, direction = np.asarray(point, dtype=float), np.asarray(direction, dtype=float)
        if (
            point.shape != (3,)
            or direction.shape != (3,)
            or not np.isfinite(point).all()
            or not np.isfinite(direction).all()
            or np.linalg.norm(direction) < 1e-12
        ):
            raise ValueError("Choose a finite point and nonzero direction.")
        direction = direction / np.linalg.norm(direction)
        offset = np.einsum("nij,nj->ni", self.inverse, point - self.origin)
        slope = self.inverse @ direction
        offset = np.c_[offset, 1 - offset.sum(axis=1)]
        slope = np.c_[slope, -slope.sum(axis=1)]
        moving = abs(slope) > 1e-12
        roots = np.zeros_like(slope)
        np.divide(-offset, slope, out=roots, where=moving)
        lower = np.where(slope > 1e-12, roots, -np.inf).max(axis=1)
        upper = np.where(slope < -1e-12, roots, np.inf).min(axis=1)
        valid = (lower <= upper) & np.all(moving | (offset >= -1e-10), axis=1)
        result = []
        for low, high in sorted(zip(lower[valid], upper[valid], strict=True)):
            if result and low <= result[-1][1] + 1e-8:
                result[-1][1] = max(result[-1][1], float(high))
            else:
                result.append([float(low), float(high)])
        return result
