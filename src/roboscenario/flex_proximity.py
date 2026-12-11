"""Conservative static-geometry proximity when flex contacts are not reported.

IPC resolves supported static pairs internally, so an empty native contact list
does not establish an unsupported cloth. This read-only check uses exact plane,
box and sphere distances, and enclosing bounds for other native geometry. It
reports proximity, not measured support forces. Pass a margin including the
cloth radius and maximum triangle edge to conservatively cover face interiors.
"""

import numpy as np


def near_static_geometry(model, data, vertices, *, margin):
    import mujoco

    result = []
    for g in range(model.ngeom):
        if not (model.geom_contype[g] or model.geom_conaffinity[g]):
            continue
        if model.body_weldid[model.geom_bodyid[g]] != 0:
            continue
        points = (np.asarray(vertices) - data.geom_xpos[g]) @ data.geom_xmat[g].reshape(3, 3)
        kind, size = int(model.geom_type[g]), model.geom_size[g]
        if kind == int(mujoco.mjtGeom.mjGEOM_PLANE):
            distance = points[:, 2]
        elif kind == int(mujoco.mjtGeom.mjGEOM_SPHERE):
            distance = np.linalg.norm(points, axis=1) - size[0]
        else:
            if kind == int(mujoco.mjtGeom.mjGEOM_BOX):
                center, half = np.zeros(3), size
            else:
                center, half = model.geom_aabb[g, :3], model.geom_aabb[g, 3:]
            q = abs(points - center) - half
            distance = np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0)
        if float(distance.min()) <= margin + float(model.geom_margin[g]):
            result.append(model.geom(g).name or f"geom {g}")
    return sorted(result)
