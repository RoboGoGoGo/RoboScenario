"""Read native visual surfaces without simplifying imported source meshes."""

import math

import numpy as np


def mesh_surface(model, mesh):
    first, count = int(model.mesh_faceadr[mesh]), int(model.mesh_facenum[mesh])
    faces = model.mesh_face[first:first+count]
    positions = model.mesh_vert[int(model.mesh_vertadr[mesh]) + faces].reshape(-1, 3)
    normals = model.mesh_normal[
        int(model.mesh_normaladr[mesh]) + model.mesh_facenormal[first:first+count]
    ].reshape(-1, 3)
    tex = model.mesh_facetexcoord[first:first+count]
    uv = None if (tex < 0).any() else model.mesh_texcoord[
        int(model.mesh_texcoordadr[mesh]) + tex
    ].reshape(-1, 2)
    return positions.copy(), normals.copy(), None if uv is None else uv.copy()


def primitive_surface(kind, size, *, sagitta_m=0.0001, uniform_uv=False):
    """Tessellate analytic geoms to a declared surface error, never imported meshes."""
    import mujoco
    import trimesh

    kind, size = int(kind), np.asarray(size)
    radius = float(max(size))
    if not math.isfinite(sagitta_m) or sagitta_m <= 0 or radius <= 0:
        raise ValueError("Declare positive analytic surface size and error")
    segments = max(16, math.ceil(np.pi / math.acos(max(-1, 1-sagitta_m/radius))))
    segments += segments % 2
    if kind == mujoco.mjtGeom.mjGEOM_BOX:
        mesh = trimesh.creation.box(extents=2*size)
    elif kind in (mujoco.mjtGeom.mjGEOM_SPHERE, mujoco.mjtGeom.mjGEOM_ELLIPSOID):
        radii = np.repeat(size[0], 3) if kind == mujoco.mjtGeom.mjGEOM_SPHERE else size
        mesh = trimesh.creation.uv_sphere(radius=1, count=(segments, 2*segments))
        mesh.apply_scale(radii)
    elif kind == mujoco.mjtGeom.mjGEOM_CYLINDER:
        mesh = trimesh.creation.cylinder(radius=1, height=2*size[1]/size[0], sections=segments)
        mesh.apply_scale(float(size[0]))
    elif kind == mujoco.mjtGeom.mjGEOM_CAPSULE:
        # Trimesh's revolve removes triangles below an absolute area cutoff.
        # Generate at unit radius before scaling so small native rounded ends
        # retain every triangle instead of being silently clipped away.
        mesh = trimesh.creation.capsule(radius=1, height=2*size[1]/size[0], count=(segments, 2*segments))
        mesh.apply_scale(float(size[0]))
        # Native capsules have centers at +/-half-length; keep this independent
        # of trimesh's capsule constructor convention.
        mesh.apply_translation([0, 0, -mesh.bounds[:, 2].mean()])
        np.testing.assert_allclose(mesh.extents[2], 2*(size[0]+size[1]), rtol=1e-10)
    else:
        raise ValueError("Unsupported visible native primitive: " + str(kind))
    p = mesh.vertices[mesh.faces].reshape(-1, 3)
    if kind == mujoco.mjtGeom.mjGEOM_BOX:
        n = np.repeat(mesh.face_normals, 3, axis=0)
        uv = np.empty((len(p), 2))
        for axis in range(3):
            mask = abs(n[:, axis]) > 0.9
            axes = [a for a in range(3) if a != axis]
            uv[mask] = p[mask][:, axes] if uniform_uv else p[mask][:, axes] / (2*size[axes]) + 0.5
    else:
        n = p.copy()
        if kind == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
            n /= size**2
        elif kind == mujoco.mjtGeom.mjGEOM_CAPSULE:
            n[:, 2] -= np.clip(p[:, 2], -size[1], size[1])
        elif kind == mujoco.mjtGeom.mjGEOM_CYLINDER:
            caps = np.repeat(abs(mesh.face_normals[:, 2]) > 0.9, 3)
            n[~caps, 2] = 0
            n[caps] = np.repeat(mesh.face_normals, 3, axis=0)[caps]
        n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-30)
        uv = np.c_[np.arctan2(p[:, 1], p[:, 0])/(2*np.pi)+0.5,
                   (p[:, 2]-mesh.bounds[0, 2])/mesh.extents[2]]
    return p, n, uv


def shell_normals(points, faces):
    triangles = points[faces]
    normal = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
    normals = np.zeros_like(points)
    for corner in range(3):
        np.add.at(normals, faces[:, corner], normal)
    if (np.linalg.norm(normals, axis=1) <= 1e-15).any():
        raise ValueError("Visible native shell has degenerate vertex normals")
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return normals


def shell_surface(model, data, flex, elements):
    first = int(model.flex_vertadr[flex])
    points = data.flexvert_xpos[first:first+int(model.flex_vertnum[flex])]
    start = int(model.flex_elemdataadr[flex])
    faces = model.flex_elem[start:start+int(model.flex_elemnum[flex])*3].reshape(-1, 3)
    normals = shell_normals(points, faces)
    indices = model.flex_elemtexcoord[start:start+len(faces)*3].reshape(-1, 3)[elements]
    uv = None if int(model.flex_texcoordadr[flex]) < 0 or (indices < 0).any() else model.flex_texcoord[
        int(model.flex_texcoordadr[flex]) + indices
    ].reshape(-1, 2)
    selected = faces[elements]
    return points[selected].reshape(-1, 3), normals[selected].reshape(-1, 3), uv, selected
