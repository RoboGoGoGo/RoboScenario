"""Conforming local edge bisection without changing a tetrahedral domain.

Every incident tetrahedron splits when an edge splits, including neighbors
outside the requested region. This avoids hanging collision faces. The tree
also rebinds points from their original parent tetrahedron without a spatial
search or a change to their embedded rest positions.
"""

import heapq
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from .tetra_geometry import signed_tet_determinants

EDGES = tuple(combinations(range(4), 2))


def barycentric(points, tetrahedra):
    edges = np.transpose(tetrahedra[:, :3] - tetrahedra[:, 3, None], (0, 2, 1))
    first = np.linalg.solve(edges, (points - tetrahedra[:, 3])[:, :, None])[:, :, 0]
    return np.column_stack((first, 1 - first.sum(1)))


@dataclass
class RefinedTetrahedra:
    nodes: np.ndarray
    elements: np.ndarray
    history: np.ndarray
    children: np.ndarray
    active_ids: np.ndarray

    def bind(self, points, original_elements, *, extrapolate=False):
        points = np.asarray(points, dtype=float)
        current = np.asarray(original_elements, dtype=np.int64).copy()
        if (
            points.shape != (len(current), 3)
            or np.any(current < 0)
            or np.any(current >= len(self.history))
        ):
            raise ValueError("Bind finite points with their known original element IDs.")
        if not np.isfinite(points).all():
            raise ValueError("Embedding points must be finite.")
        for _ in range(100):
            changing = np.flatnonzero(self.children[current, 0] >= 0)
            if not len(changing):
                break
            left = self.children[current[changing], 0]
            weights = barycentric(points[changing], self.nodes[self.history[left]])
            if extrapolate:
                right = self.children[current[changing], 1]
                other = barycentric(points[changing], self.nodes[self.history[right]])
                inside = np.maximum(-weights, 0).sum(1) <= np.maximum(-other, 0).sum(1)
            else:
                inside = weights.min(1) >= -1e-10
            current[changing] = np.where(inside, left, self.children[current[changing], 1])
        else:
            raise ValueError("The refinement tree exceeded its bounded depth.")
        ids = self.history[current]
        weights = barycentric(points, self.nodes[ids])
        if not extrapolate and (weights.min() < -1e-8 or weights.max() > 1 + 1e-8):
            raise ValueError("A binding point escaped its original physical tetrahedron.")
        if not extrapolate:
            weights = np.clip(weights, 0, 1)
        weights /= weights.sum(1, keepdims=True)
        reconstructed = np.einsum("ni,nij->nj", weights, self.nodes[ids])
        if np.max(np.linalg.norm(points - reconstructed, axis=1), initial=0) > 1e-10:
            raise ValueError("Refinement changed an embedded rest position.")
        return ids, weights


def refine_tetrahedra(nodes, elements, *, minimum, maximum, edge_limit, max_elements=150000):
    nodes = np.asarray(nodes, dtype=float)
    elements = np.asarray(elements, dtype=np.int64)
    minimum, maximum = np.asarray(minimum, dtype=float), np.asarray(maximum, dtype=float)
    if nodes.ndim != 2 or nodes.shape[1] != 3 or elements.ndim != 2 or elements.shape[1] != 4:
        raise ValueError("Choose three-dimensional nodes and tetrahedral elements.")
    if (
        minimum.shape != (3,)
        or maximum.shape != (3,)
        or np.any(minimum >= maximum)
        or not np.isfinite([minimum, maximum]).all()
        or not np.isfinite(edge_limit)
        or edge_limit <= 0
    ):
        raise ValueError("Choose a finite refinement box and positive edge length.")
    if not np.isfinite(nodes).all() or np.any(elements < 0) or np.any(elements >= len(nodes)):
        raise ValueError("The original tetrahedral domain must be finite and indexed correctly.")
    determinants = signed_tet_determinants(nodes[elements])
    if np.any(abs(determinants) < 1e-18):
        raise ValueError("Do not refine degenerate original tetrahedra.")
    positions = list(nodes.copy())
    history = [tuple(map(int, row)) for row in elements]
    children = [[-1, -1] for _ in elements]
    active, incidence, queue = set(range(len(elements))), {}, []

    def edges_of(ids):
        return [tuple(sorted((ids[a], ids[b]))) for a, b in EDGES]

    def register(tid):
        ids = history[tid]
        for edge in edges_of(ids):
            incidence.setdefault(edge, set()).add(tid)
        points = np.array([positions[i] for i in ids])
        if np.any(points.max(0) < minimum) or np.any(points.min(0) > maximum):
            return
        lengths = [float(np.linalg.norm(positions[ids[a]] - positions[ids[b]])) for a, b in EDGES]
        longest = int(np.argmax(lengths))
        if lengths[longest] > edge_limit * (1 + 1e-12):
            a, b = EDGES[longest]
            heapq.heappush(queue, (-lengths[longest], tid, tuple(sorted((ids[a], ids[b])))))

    for tid in sorted(active):
        register(tid)
    while queue:
        _, selected, edge = heapq.heappop(queue)
        if selected not in active:
            continue
        incident = sorted(incidence[edge])
        if len(active) + len(incident) > max_elements:
            raise ValueError("The conforming refinement exceeded the declared element budget.")
        midpoint = len(positions)
        positions.append((positions[edge[0]] + positions[edge[1]]) / 2)
        pending = []
        for tid in incident:
            ids = history[tid]
            for key in edges_of(ids):
                incidence[key].remove(tid)
                if not incidence[key]:
                    del incidence[key]
            active.remove(tid)
            descendants = []
            for endpoint in edge:
                row = list(ids)
                row[row.index(endpoint)] = midpoint
                child = len(history)
                history.append(tuple(row))
                children.append([-1, -1])
                active.add(child)
                descendants.append(child)
                pending.append(child)
            children[tid] = descendants
        for tid in pending:
            register(tid)
    ids = np.array(sorted(active), dtype=np.int64)
    history = np.asarray(history, dtype=np.int64)
    return RefinedTetrahedra(
        np.asarray(positions), history[ids], history, np.asarray(children), ids
    )
