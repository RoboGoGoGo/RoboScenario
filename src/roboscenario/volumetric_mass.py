"""Uniform material density with tetrahedral volume-lumped vertex masses."""

import numpy as np

from .tetra_geometry import signed_tet_determinants


def volume_lumped_masses(nodes, elements, total_mass):
    nodes, elements = np.asarray(nodes, dtype=float), np.asarray(elements, dtype=np.int64)
    if not np.isfinite(total_mass) or total_mass <= 0:
        raise ValueError("Choose a positive finite material mass.")
    volumes = abs(signed_tet_determinants(nodes[elements])) / 6
    if not np.isfinite(volumes).all() or np.any(volumes <= 0):
        raise ValueError("Volume lumping requires finite, nondegenerate tetrahedra.")
    masses = np.bincount(elements.ravel(), weights=np.repeat(volumes / 4, 4), minlength=len(nodes))
    if len(masses) != len(nodes) or np.any(masses <= 0):
        raise ValueError("Every native material vertex must belong to positive volume.")
    return total_mass * masses / masses.sum()


def configure_native_volume_mass(model, data, nodes, elements, total_mass):
    """Configure one full-coordinate native solid at time zero, before control.

    MuJoCo's direct flexcomp assigns equal mass per vertex. Local refinement
    requires volume weighting so mesh density does not change material density.
    This configuration intentionally differs from the original uniform-point
    model. It does not alter robot masses, geometry, controls or object poses.
    """
    import mujoco

    if float(data.time) != 0 or model.nflex != 1 or len(model.flex_vertbodyid) != len(nodes):
        raise ValueError("Configure a single full-coordinate solid before any native step.")
    bodies = np.asarray(model.flex_vertbodyid, dtype=int)
    if np.any(bodies <= 0) or len(np.unique(bodies)) != len(bodies):
        raise ValueError("Volume lumping requires one distinct, unpinned native body per vertex.")
    old = model.body_mass[bodies].copy()
    if np.any(old <= 0):
        raise ValueError("Native material bodies must have positive initial masses.")
    before = {name: getattr(data, name).copy() for name in ("qpos", "qvel", "ctrl")}
    masses = volume_lumped_masses(nodes, elements, total_mass)
    model.body_inertia[bodies] *= (masses / old)[:, None]
    model.body_mass[bodies] = masses
    mujoco.mj_setConst(model, data)
    mujoco.mj_forward(model, data)
    if any(not np.array_equal(getattr(data, name), value) for name, value in before.items()):
        raise RuntimeError("Native mass initialization changed a pose, velocity or control.")
    return dict(
        distribution="uniform-volume-lumped",
        mass_kg=float(masses.sum()),
        density_kg_m3=float(
            total_mass / (abs(signed_tet_determinants(np.asarray(nodes)[elements])).sum() / 6)
        ),
        rest_center_of_mass_m=(masses @ np.asarray(nodes) / masses.sum()).tolist(),
    )
