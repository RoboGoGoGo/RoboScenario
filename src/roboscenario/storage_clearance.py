"""Independent native geometry sweeps for an installed articulated assembly."""

import numpy as np


def inspect_clearance(model, actual, *, body, fixtures, floor="floor", samples=37):
    import mujoco

    root = model.body(body).id
    descendants = {root}
    for b in range(root + 1, model.nbody):
        if int(model.body_parentid[b]) in descendants:
            descendants.add(b)
    contacts = {
        g
        for g in range(model.ngeom)
        if int(model.geom_bodyid[g]) in descendants
        and (model.geom_contype[g] or model.geom_conaffinity[g])
    }
    visual = [
        g
        for g in range(model.ngeom)
        if int(model.geom_bodyid[g]) in descendants
        and model.geom_group[g] == 1
        and model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH
    ]
    external = np.array(
        [
            g
            for g in range(model.ngeom)
            if g not in contacts
            and int(model.geom_bodyid[g]) not in descendants
            and (model.geom_contype[g] or model.geom_conaffinity[g])
        ],
        dtype=int,
    )
    data = mujoco.MjData(model)
    data.qpos[:] = actual.qpos
    floor_id = model.geom(floor).id
    checks = []

    def inspect(label):
        mujoco.mj_forward(model, data)
        nearest = 0.02
        pair = None
        vertices = {}

        def mesh_vertices(g):
            if g not in vertices:
                mesh = int(model.geom_dataid[g])
                start = int(model.mesh_vertadr[mesh])
                count = int(model.mesh_vertnum[mesh])
                vertices[g] = (
                    model.mesh_vert[start : start + count] @ data.geom_xmat[g].reshape(3, 3).T
                    + data.geom_xpos[g]
                )
            return vertices[g]

        def bounds(g):
            rotation = data.geom_xmat[g].reshape(3, 3)
            if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
                v = mesh_vertices(g)
                return v.min(0), v.max(0)
            if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
                half = np.abs(rotation) @ model.geom_size[g]
            else:
                half = np.full(3, model.geom_rbound[g])
            return data.geom_xpos[g] - half, data.geom_xpos[g] + half

        external_bounds = {int(g): bounds(int(g)) for g in external}
        certificates = 0
        for g in contacts:
            lo, hi = bounds(g)
            distance = np.linalg.norm(data.geom_xpos[external] - data.geom_xpos[g], axis=1)
            candidates = external[
                distance <= model.geom_rbound[g] + model.geom_rbound[external] + 0.02
            ]
            for other in candidates:
                other = int(other)
                low, high = external_bounds[other]
                gap = float(np.max(np.maximum(lo - high, low - hi)))
                if other == floor_id:
                    # A half-space containing the finite floor gives a
                    # conservative signed separation bound. Avoid querying
                    # degenerate, nearly touching mesh/large-box pairs whose
                    # native distance witnesses can be inconsistent.
                    local = (mesh_vertices(g) - data.geom_xpos[floor_id]) @ data.geom_xmat[
                        floor_id
                    ].reshape(3, 3)
                    separation = float(local[:, 2].min() - model.geom_size[floor_id, 2])
                    certificates += 1
                elif gap >= -1e-8:
                    # World AABBs provide an independent separating-plane
                    # certificate; overlap still goes through native CCD.
                    separation = max(0.0, gap)
                    certificates += 1
                else:
                    separation = float(mujoco.mj_geomDistance(model, data, g, other, 0.02, None))
                if separation < nearest:
                    nearest, pair = separation, [model.geom(g).name, model.geom(int(other)).name]
        margin = float("inf")
        for g in visual:
            mesh = int(model.geom_dataid[g])
            start = int(model.mesh_vertadr[mesh])
            count = int(model.mesh_vertnum[mesh])
            vertices = (
                model.mesh_vert[start : start + count] @ data.geom_xmat[g].reshape(3, 3).T
                + data.geom_xpos[g]
            )
            local = (vertices - data.geom_xpos[floor_id]) @ data.geom_xmat[floor_id].reshape(3, 3)
            margin = min(
                margin, float(np.min(model.geom_size[floor_id, :2] - np.abs(local[:, :2])))
            )
        row = dict(
            configuration=label,
            external_separation_lower_bound_m=nearest,
            separating_plane_certificates=certificates,
            nearest_pair=pair,
            visual_floor_margin_m=margin,
            passed=nearest >= -0.003 and margin >= 0.005,
        )
        checks.append(row)
        assert row["passed"], row

    inspect("source reset")
    original = data.qpos.copy()
    for fixture in fixtures:
        if not fixture.get("joint"):
            continue
        joint = model.joint(fixture["joint"])
        q = int(joint.qposadr[0])
        for fraction in np.linspace(0, 1, samples):
            data.qpos[:] = original
            data.qpos[q] = float(joint.range[0] + fraction * (joint.range[1] - joint.range[0]))
            inspect(fixture["id"] + f" {fraction:.5f}")
    data.qpos[:] = original
    for fixture in fixtures:
        if fixture.get("joint"):
            joint = model.joint(fixture["joint"])
            data.qpos[int(joint.qposadr[0])] = joint.range[1]
    inspect("all storage open")
    return dict(
        passed=True,
        scope="Independent separating-plane bounds, native CCD on unresolved overlaps and full visual-mesh footprint at sampled joint configurations. Distances are conservative bounds, not exact clearances. Independent data; no execution pose changes.",
        configurations=len(checks),
        checks=checks,
    )
