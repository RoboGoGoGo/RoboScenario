"""Geometry-only grasp proposals from current native rigid mesh contacts.

No object poses or simulator parameters are edited. Proposals still need robot
reachability, collision checks and a physical two-pad hold/release test. Native
state is privileged information; this is not a vision or learned grasp policy.
"""

import math

import numpy as np


def mesh_contact_grasps(
    model, data, body, *, opening=0.08, limit=24, samples=5, minimum_alignment=0.85
):
    """Sample horizontal jaw axes and opposing hits on native contact meshes.

    Geometry groups 0 and 3 contain physical geoms in the room profiles. Groups
    1 and 2 hold source visuals and are excluded. Nearby obstacles still need
    robot motion checks. Width alone does not establish force closure or
    successful manipulation.
    """
    import mujoco

    if not 0 < opening <= 0.2 or not 1 <= limit <= 256 or not 2 <= samples <= 12:
        raise ValueError("Choose a bounded jaw opening and sampling budget.")
    root = model.body(body).id if isinstance(body, str) else int(body)
    if not 0 < root < model.nbody:
        raise ValueError("Choose a movable object body.")
    bodies = {root}
    for index in range(root + 1, model.nbody):
        if model.body_parentid[index] in bodies:
            bodies.add(index)
    groups = np.array([1, 0, 0, 1, 0, 0], dtype=np.uint8)
    geoms = [
        g
        for g in range(model.ngeom)
        if model.geom_bodyid[g] in bodies
        and (model.geom_contype[g] or model.geom_conaffinity[g])
        and groups[model.geom_group[g]]
    ]
    if not geoms or any(model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH for g in geoms):
        raise ValueError("Grasp sampling currently requires native rigid mesh contacts.")
    if not 0 <= minimum_alignment <= 1:
        raise ValueError("Choose a valid opposing-normal alignment.")
    vertices, surfaces = [], {}
    for g in geoms:
        mesh = model.geom_dataid[g]
        first, count = model.mesh_vertadr[mesh], model.mesh_vertnum[mesh]
        points = model.mesh_vert[first : first + count]
        world = points @ data.geom_xmat[g].reshape(3, 3).T + data.geom_xpos[g]
        vertices.append(world)
        first_face, count_face = model.mesh_faceadr[mesh], model.mesh_facenum[mesh]
        triangles = world[model.mesh_face[first_face : first_face + count_face]]
        centers = triangles.mean(1)
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        length = np.linalg.norm(normals, axis=1)
        keep = length > 1e-12
        centers, normals = centers[keep], normals[keep] / length[keep, None]
        normals[(normals * (centers - world.mean(0))).sum(1) < 0] *= -1
        surfaces[g] = centers, normals
    points = np.concatenate(vertices)
    low, high = points.min(0), points.max(0)
    if high[2] - low[2] <= 0.032:
        return []
    axes = [np.array([math.cos(a), math.sin(a), 0.0]) for a in np.arange(4) * math.pi / 4]
    span = float(np.linalg.norm(high - low) + 0.01)
    coordinates = [
        np.linspace(
            low[k] + (high[k] - low[k]) * 0.15, high[k] - (high[k] - low[k]) * 0.15, samples
        )
        for k in (0, 1)
    ]
    # Keep the 16 mm Panda pad below the top edge, with 2 mm margin.
    heights = np.linspace(low[2] + 0.02, high[2] - 0.010, samples)
    proposals, seen = [], set()
    for height in heights:
        for x in coordinates[0]:
            for y in coordinates[1]:
                center = np.array([x, y, height])
                for axis in axes:
                    hits, hit_geoms = [], []
                    for sign in (-1, 1):
                        origin, direction = center + sign * span * axis, -sign * axis
                        intersections = [
                            (mujoco.mj_rayMesh(model, data, g, origin, direction), g) for g in geoms
                        ]
                        intersections = [hit for hit in intersections if hit[0] >= 0]
                        if not intersections:
                            break
                        # Unlike mj_ray, the per-mesh query includes the
                        # transparent contact hulls hidden from the viewport.
                        distance, geom_id = min(intersections)
                        hits.append(origin + distance * direction)
                        hit_geoms.append(geom_id)
                    if len(hits) != 2:
                        continue
                    width = float(np.linalg.norm(hits[1] - hits[0]))
                    if not 0.008 <= width <= opening - 0.008:
                        continue
                    contact_normals, alignment = [], []
                    for index, (hit, geom) in enumerate(zip(hits, hit_geoms)):
                        centers, normals = surfaces[geom]
                        distances = abs(((hit - centers) * normals).sum(1))
                        normal = normals[distances <= distances.min() + 1e-5].mean(0)
                        normal /= max(np.linalg.norm(normal), 1e-12)
                        contact_normals.append(normal.tolist())
                        alignment.append(float(normal @ (-axis if index == 0 else axis)))
                    if min(alignment) < minimum_alignment:
                        continue
                    point = (hits[0] + hits[1]) / 2
                    key = tuple(np.round(np.r_[point / 0.003, axis[:2] * 10]).astype(int))
                    if key in seen:
                        continue
                    seen.add(key)
                    score = float(
                        np.linalg.norm(point[:2] - data.xipos[root, :2])
                        + 0.2 * (high[2] - point[2])
                        + 0.1 * width
                        + 0.015 * (2 - sum(alignment))
                    )
                    proposals.append(
                        dict(
                            center_m=point.tolist(),
                            closing_axis=axis.tolist(),
                            width_m=width,
                            contact_points_m=[hit.tolist() for hit in hits],
                            contact_geoms=hit_geoms,
                            normal_alignment=alignment,
                            contact_normals=contact_normals,
                            cost=score,
                        )
                    )
    return sorted(proposals, key=lambda candidate: candidate["cost"])[:limit]
