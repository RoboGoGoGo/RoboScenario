"""Rotation-invariant continuum-shell deformation and plane-stress energy."""

import numpy as np


class MembraneMetrics:
    def __init__(self, vertices, faces, *, young=2e6, poisson=0.3, thickness=0.0006):
        self.faces = np.asarray(faces)
        triangle = np.asarray(vertices)[self.faces]
        u, v = triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0]
        length = np.linalg.norm(u, axis=1)
        projection = np.einsum("ij,ij->i", u, v) / length
        height = np.sqrt(np.maximum(0, (v * v).sum(1) - projection**2))
        if not np.isfinite(triangle).all() or (length <= 1e-10).any() or (height <= 1e-10).any():
            raise ValueError("A membrane reference requires nondegenerate triangles")
        self.inverse = np.zeros((len(triangle), 2, 2))
        self.inverse[:, 0, 0] = 1 / length
        self.inverse[:, 0, 1] = -projection / (length * height)
        self.inverse[:, 1, 1] = 1 / height
        self.area = length * height / 2
        self.mu = young / (2 * (1 + poisson))
        self.lam = young * poisson / (1 - poisson**2)
        self.thickness = thickness

    def measure(self, positions):
        triangle = np.asarray(positions)[self.faces]
        current = np.stack(
            (triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0]), axis=2
        )
        deformation = current @ self.inverse
        gram = np.swapaxes(deformation, 1, 2) @ deformation
        eigenvalues = np.linalg.eigvalsh(gram)
        stretches = np.sqrt(np.maximum(0, eigenvalues))
        green = (gram - np.eye(2)) / 2
        trace = np.trace(green, axis1=1, axis2=2)
        energy = (
            self.thickness
            * (self.area * (self.mu * (green**2).sum((1, 2)) + self.lam * trace**2 / 2)).sum()
        )
        area = stretches.prod(1)
        return dict(
            minimum_principal_stretch=float(stretches.min()),
            maximum_principal_stretch=float(stretches.max()),
            minimum_area_ratio=float(area.min()),
            maximum_area_ratio=float(area.max()),
            analytic_membrane_strain_energy_j=float(energy),
        )
