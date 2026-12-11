"""Circular rod poses from native flex nodes, retaining its physical radius."""

import numpy as np


def rod_nodes(model, data, flex):
    if int(model.flex_dim[flex]) != 1:
        raise ValueError("Use a native one-dimensional flex rod")
    first, count = int(model.flex_vertadr[flex]), int(model.flex_vertnum[flex])
    points = data.flexvert_xpos[first:first+count]
    start, edges = int(model.flex_elemdataadr[flex]), int(model.flex_elemnum[flex])
    pairs = model.flex_elem[start:start+2*edges].reshape(-1,2)
    if pairs.min()<0 or pairs.max()>=count or not np.isfinite(points).all():
        raise ValueError("Native rod indexing or positions changed")
    return points,pairs,float(model.flex_radius[flex])


def segment_pose(a, b):
    """A unit Z-axis cylinder spans the exact native segment, with fixed radius."""
    from scipy.spatial.transform import Rotation

    delta = np.asarray(b)-a
    length = float(np.linalg.norm(delta))
    if length < 1e-8 or not np.isfinite(length):
        raise ValueError("The native rod has a collapsed segment")
    z = delta/length
    up = [0,1,0] if abs(z[2])>.95 else [0,0,1]
    x = np.cross(up,z)
    x /= np.linalg.norm(x)
    y = np.cross(z,x)
    return dict(
        translation=((np.asarray(a)+b)/2).tolist(),
        rotation=Rotation.from_matrix(np.column_stack([x,y,z])).as_quat().tolist(),
        scale=[1,1,length],
    )
