"""Reorder sibling cloth node declarations; preserve native physical fields."""

from xml.etree import ElementTree as ET

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import reverse_cuthill_mckee


def reorder_node_bodies(xml, model, *, flex=0):
    start, count = int(model.flex_vertadr[flex]), int(model.flex_vertnum[flex])
    bodies = model.flex_vertbodyid[start : start + count]
    parents = np.unique(model.body_parentid[bodies])
    if (
        len(parents) != 1
        or len(np.unique(bodies)) != count
        or not np.all(model.body_dofnum[bodies] == 3)
    ):
        raise ValueError("Reordering requires unique sibling nodes with three translational DOFs")
    first, number = int(model.flex_edgeadr[flex]), int(model.flex_edgenum[flex])
    edges = model.flex_edge[first : first + number].copy()
    if edges.max() >= count:
        edges -= start
    adjacency = coo_matrix(
        (
            np.ones(2 * len(edges)),
            (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]]),
        ),
        shape=(count, count),
    ).tocsr()
    permutation = reverse_cuthill_mckee(adjacency, symmetric_mode=True)
    inverse = np.empty(count, dtype=int)
    inverse[permutation] = np.arange(count)
    root = ET.fromstring(xml)
    parent = root.find(".//body[@name='" + model.body(int(parents[0])).name + "']")
    if parent is None:
        raise ValueError("Native cloth parent is missing")
    names = [model.body(int(i)).name for i in bodies]
    children = {node.get("name"): node for node in parent.findall("body")}
    if set(children) != set(names):
        raise ValueError("Keep unrelated articulated bodies out of cloth node reordering")
    for node in list(children.values()):
        parent.remove(node)
    for index in permutation:
        parent.append(children[names[int(index)]])
    return ET.tostring(root, encoding="unicode"), dict(
        order="Reverse Cuthill-McKee on the cloth edge graph",
        nodes=count,
        maximum_edge_index_span_before=int(abs(edges[:, 0] - edges[:, 1]).max()),
        maximum_edge_index_span_after=int(abs(inverse[edges[:, 0]] - inverse[edges[:, 1]]).max()),
        geometry_changed=False,
        masses_changed=False,
        native_force_or_tolerance_changed=False,
        logical_flex_vertex_order_unchanged=True,
        node_body_declaration_order=permutation.tolist(),
    )
