"""Explicit manual hem forces for an unpinned native garment, not a robot grasp."""

import numpy as np


class GarmentHemGrip:
    def __init__(self, model, data, mesh, *, maximum_force_n=3.0):
        self.model, self.data = model, data
        vertices = mesh["vertices_m"]
        distance = vertices[:, 0] ** 2 + (vertices[:, 1] + 0.36) ** 2
        self.nodes = np.argsort(distance)[:7]
        self.bodies = model.flex_vertbodyid[self.nodes]
        if not np.all(model.body_dofnum[self.bodies] == 3):
            raise ValueError("Manual hem grip requires unpinned native XYZ cloth nodes")
        self.dofs = model.body_dofadr[self.bodies, None] + np.arange(3)
        self.offsets = data.flexvert_xpos[self.nodes].copy()
        self.target = self.offsets.mean(0)
        self.offsets -= self.target
        self.maximum_force_n = float(maximum_force_n)
        if not np.isfinite(maximum_force_n) or not 0.1 <= maximum_force_n <= 3:
            raise ValueError("Choose a bounded manual garment force")
        self.mass = float(mesh["vertex_mass_kg"].sum())
        self.peak_force_n = 0.0
        self.active = True

    def before_step(self):
        if not self.active:
            return
        count = len(self.nodes)
        # Native source point bodies have world-aligned translational joints.
        # A rotation would require a new world force/velocity binding.
        np.testing.assert_allclose(
            self.data.xmat[self.bodies].reshape(-1, 3, 3),
            np.broadcast_to(np.eye(3), (count, 3, 3)),
            atol=1e-12,
        )
        positions = self.data.flexvert_xpos[self.nodes]
        velocity = self.data.qvel[self.dofs]
        gravity = np.array([0, 0, self.mass * 9.81 / count])
        forces = (
            (30 / count) * (self.target + self.offsets - positions)
            - (2 / count) * velocity
            + gravity
        )
        norms = np.linalg.norm(forces, axis=1)
        forces *= np.minimum(1, self.maximum_force_n / count / np.maximum(norms, 1e-12))[:, None]
        self.data.xfrc_applied[self.bodies, :3] = forces
        total = float(np.linalg.norm(forces, axis=1).sum())
        self.peak_force_n = max(self.peak_force_n, total)
        if total > self.maximum_force_n + 1e-10:
            raise RuntimeError("Manual garment force bound exceeded")

    def release(self):
        self.data.xfrc_applied[self.bodies] = 0
        self.active = False
