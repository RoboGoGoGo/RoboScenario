"""Independent conservative clearances for native articulated furniture."""

import numpy as np


def inspect(model, actual, fixtures, samples=21, passengers=None):
    import mujoco

    data = mujoco.MjData(model)
    data.qpos[:] = actual.qpos
    mujoco.mj_forward(model, data)
    passenger_offsets = {}
    for fixture in fixtures:
        if not fixture.get("joint"):
            continue
        joint = model.joint(fixture["joint"])
        if joint.type[0] != mujoco.mjtJoint.mjJNT_SLIDE:
            continue
        passenger_offsets[fixture["id"]] = [
            (int(model.joint(name + "_free").qposadr[0]), data.xaxis[joint.id].copy())
            for name in (passengers or {}).get(fixture["id"], [])
        ]
    physical = np.array(
        [g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]],
        dtype=int,
    )
    joints = [f for f in fixtures if f.get("joint")]
    checks = []
    bounds_cache = {}

    def bounds(g):
        if g in bounds_cache:
            return bounds_cache[g]
        rotation = data.geom_xmat[g].reshape(3, 3)
        if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            half = abs(rotation) @ model.geom_size[g]
        elif model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mesh = model.geom_dataid[g]
            start, count = model.mesh_vertadr[mesh], model.mesh_vertnum[mesh]
            vertices = model.mesh_vert[start : start + count] @ rotation.T + data.geom_xpos[g]
            bounds_cache[g] = vertices.min(0), vertices.max(0)
            return bounds_cache[g]
        else:
            half = np.full(3, model.geom_rbound[g])
        bounds_cache[g] = data.geom_xpos[g] - half, data.geom_xpos[g] + half
        return bounds_cache[g]

    def check(label, active):
        mujoco.mj_forward(model, data)
        bounds_cache.clear()
        body_ids = {model.body(f["body"]).id for f in active}
        moving = [int(g) for g in physical if int(model.geom_bodyid[g]) in body_ids]
        nearest, pair, certificates, queries = 0.02, None, 0, 0
        for g in moving:
            lo, hi = bounds(g)
            candidates = physical[
                np.linalg.norm(data.geom_xpos[physical] - data.geom_xpos[g], axis=1)
                <= model.geom_rbound[physical] + model.geom_rbound[g] + 0.02
            ]
            for other in candidates:
                other = int(other)
                if model.geom_bodyid[g] == model.geom_bodyid[other]:
                    continue
                low, high = bounds(other)
                gap = float(np.max(np.maximum(lo - high, low - hi)))
                if gap >= -1e-8:
                    distance = max(0.0, gap)
                    certificates += 1
                else:
                    distance = float(mujoco.mj_geomDistance(model, data, g, other, 0.02, None))
                    queries += 1
                if distance < nearest:
                    nearest, pair = distance, [model.geom(g).name, model.geom(other).name]
        row = dict(
            configuration=label,
            separation_lower_bound_m=nearest,
            nearest_pair=pair,
            separating_plane_certificates=certificates,
            native_distance_queries=queries,
            passed=nearest >= -0.001,
        )
        checks.append(row)
        if not row["passed"]:
            raise ValueError(str(row))

    for fixture in joints:
        joint = model.joint(fixture["joint"])
        q = int(joint.qposadr[0])
        for fraction in np.linspace(0, 1, samples):
            data.qpos[:] = actual.qpos
            data.qpos[q] = joint.range[0] + fraction * (joint.range[1] - joint.range[0])
            for address, axis in passenger_offsets.get(fixture["id"], []):
                data.qpos[address : address + 3] += axis * (data.qpos[q] - actual.qpos[q])
            check(fixture["id"] + f" {fraction:.4f}", [fixture])
    data.qpos[:] = actual.qpos
    for fixture in joints:
        joint = model.joint(fixture["joint"])
        data.qpos[int(joint.qposadr[0])] = joint.range[1]
        for address, axis in passenger_offsets.get(fixture["id"], []):
            data.qpos[address : address + 3] += axis * (
                joint.range[1] - actual.qpos[int(joint.qposadr[0])]
            )
    check("all storage open", joints)
    return dict(
        passed=True,
        configurations=len(checks),
        checks=checks,
        scope="Conservative separating bounds and native CCD at sampled joint poses, against carcass, other furniture and loose props. Declared drawer passengers retain local position in this geometric diagnostic; their native contact transport is checked separately. Independent data; no execution pose assistance.",
    )
