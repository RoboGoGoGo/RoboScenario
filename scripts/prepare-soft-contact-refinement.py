"""Refine physical contact cells while retaining the original full scanned skin."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import trimesh

from roboscenario.tetra_geometry import signed_tet_determinants
from roboscenario.tetra_refinement import refine_tetrahedra


def boundary(elements):
    faces = np.concatenate(
        [elements[:, indices] for indices in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))]
    )
    _, index, count = np.unique(
        np.sort(faces, axis=1), axis=0, return_index=True, return_counts=True
    )
    if count.max() > 2:
        raise ValueError("The physical tetrahedra have a nonmanifold face.")
    return faces[index[count == 1]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--edge", type=float, default=0.01)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(
        args.source
        or Path(__file__).resolve().parents[1] / "runs/asset-candidates/teddy-soft-regular-grid-v1"
    ).resolve()
    raw = (source / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    for name, digest in manifest["files"].items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise ValueError("The qualified parent physical/visual asset changed.")
    with np.load(source / "physics.npz", allow_pickle=False) as arrays:
        nodes, elements = arrays["nodes"], arrays["elements"]
    with np.load(source / "skin.npz", allow_pickle=False) as arrays:
        skin = {name: arrays[name].copy() for name in arrays.files}
    parent_boundary = trimesh.Trimesh(nodes, boundary(elements), process=False)
    if not parent_boundary.is_watertight:
        raise ValueError(
            "The parent physical volume has nonmanifold boundary edges; repair it before local refinement."
        )
    minimum, maximum = np.array([-0.11, 0.02, 0.04]), np.array([0.05, 0.145, 0.135])
    started = time.monotonic()
    refined = refine_tetrahedra(
        nodes, elements, minimum=minimum, maximum=maximum, edge_limit=args.edge
    )
    owners = np.empty(len(refined.history), dtype=np.int64)
    owners[: len(elements)] = np.arange(len(elements))
    for i, children in enumerate(refined.children):
        if children[0] >= 0:
            owners[children] = owners[i]
    old_det = signed_tet_determinants(nodes[elements])
    new_det = signed_tet_determinants(refined.nodes[refined.elements])
    np.testing.assert_array_equal(np.sign(new_det), np.sign(old_det[owners[refined.active_ids]]))
    summed = np.bincount(owners[refined.active_ids], weights=abs(new_det), minlength=len(elements))
    np.testing.assert_allclose(summed, abs(old_det), rtol=1e-12, atol=1e-18)
    matrix = np.transpose(
        refined.nodes[refined.elements][:, :3] - refined.nodes[refined.elements][:, 3, None],
        (0, 2, 1),
    )
    singular = np.linalg.svd(matrix, compute_uv=False)
    condition = singular[:, 0] / singular[:, -1]
    if condition.max() > 30 or singular[:, -1].min() < 0.0005:
        raise ValueError("The locally refined cells exceed the declared shape-conditioning limits.")
    lookup = {tuple(sorted(row)): i for i, row in enumerate(elements)}
    source_owners = np.array([lookup.get(tuple(sorted(row)), -1) for row in skin["node_ids"]])
    embedded = np.einsum("ni,nij->nj", skin["weights"], nodes[skin["node_ids"]])
    node_ids, weights = skin["node_ids"].copy(), skin["weights"].copy()
    selected = np.flatnonzero(source_owners >= 0)
    refined_ids, refined_weights = refined.bind(
        embedded[selected], source_owners[selected], extrapolate=True
    )
    bounded = np.maximum(-refined_weights, 0).sum(1) <= 0.25
    node_ids[selected[bounded]], weights[selected[bounded]] = (
        refined_ids[bounded],
        refined_weights[bounded],
    )
    rebound = np.einsum("ni,nij->nj", weights, refined.nodes[node_ids])
    error = float(np.linalg.norm(embedded - rebound, axis=1).max())
    old_surface = trimesh.Trimesh(nodes, boundary(elements), process=False)
    new_boundary = boundary(refined.elements)
    new_surface = trimesh.Trimesh(refined.nodes, new_boundary, process=False)
    if not old_surface.is_watertight or not new_surface.is_watertight:
        raise ValueError("Refinement introduced an open boundary or hanging edge.")
    centroids = refined.nodes[new_boundary].mean(1)
    maximum_distance = 0.0
    for first in range(0, len(centroids), 512):
        distance = trimesh.proximity.closest_point(old_surface, centroids[first : first + 512])[1]
        maximum_distance = max(maximum_distance, float(distance.max()))
    if maximum_distance > 1e-10:
        raise ValueError("Refinement introduced a boundary inside or outside the original domain.")
    skin["node_ids"], skin["weights"] = node_ids, weights
    np.savez_compressed(args.output / "physics.npz", nodes=refined.nodes, elements=refined.elements)
    np.savez_compressed(args.output / "skin.npz", **skin)
    np.savez_compressed(
        args.output / "refinement.npz",
        history=refined.history,
        children=refined.children,
        active_ids=refined.active_ids,
    )
    for name in ("vertices", "faces", "uv"):
        with np.load(source / "skin.npz", allow_pickle=False) as original:
            np.testing.assert_array_equal(skin[name], original[name])
    manifest.update(
        parent_physical_folder=str(source),
        parent_manifest_sha256=hashlib.sha256(raw).hexdigest(),
        physical_proxy="conforming local edge bisection; unchanged parent volume and boundary",
        nodes=len(refined.nodes),
        tetrahedra=len(refined.elements),
        physical_volume_m3=float(abs(new_det).sum() / 6),
        adaptive_region_minimum_m=minimum.tolist(),
        adaptive_region_maximum_m=maximum.tolist(),
        adaptive_maximum_edge_m=args.edge,
        maximum_rest_shape_condition=float(condition.max()),
        minimum_rest_singular_value_m=float(singular[:, -1].min()),
        maximum_boundary_centroid_distance_m=maximum_distance,
        skin_embedded_rest_reconstruction_max_error_m=error,
        refined_visual_bindings=int(bounded.sum()),
        retained_original_bounded_visual_bindings=int(len(node_ids) - bounded.sum()),
        nodal_mass_distribution="uniform-volume-lumped",
        authored_mass_kg=0.24,
        native_material_qualified=False,
        physical_calibration=False,
        recording=False,
        files={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in args.output.glob("*.npz")
        },
        preparation_wall_seconds=time.monotonic() - started,
    )
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                nodes=manifest["nodes"],
                tetrahedra=manifest["tetrahedra"],
                maximum_rest_condition=manifest["maximum_rest_shape_condition"],
                boundary_error_m=maximum_distance,
                skin_embedding_error_m=error,
                full_original_visual_arrays_unchanged=True,
                seconds=manifest["preparation_wall_seconds"],
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
