"""Prepare a volumetric contact candidate and keep the full original scan skin.

The separate tetrahedral physics mesh is a declared approximation. Original
visual faces, UVs and 4K texture remain intact. No material calibration or robot
grasp qualification is implied, and no simulator episodes are generated.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import tetgen
import trimesh
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes


def regular_source_tets(solid, pitch):
    """A conforming tetrahedral grid with no contour slivers; source skin stays separate."""
    from scipy.ndimage import label

    low, high = solid.bounds
    multiples = np.array([3, 4, 2])
    counts = ((np.ceil((high - low) / pitch).astype(int) + multiples - 1) // multiples) * multiples
    if np.prod(counts) > 1000000:
        raise ValueError("The requested physical grid exceeds the preparation budget.")
    spacing = (high - low) / counts
    grid = np.stack(np.meshgrid(*[np.arange(n) for n in counts], indexing="ij"), axis=-1)
    inside = solid.contains((grid.reshape(-1, 3) + 0.5) * spacing + low).reshape(tuple(counts))
    labels, components = label(inside)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    if not sizes.any():
        raise ValueError("The physical grid does not resolve the enclosed source.")
    voxels = np.argwhere(labels == int(np.argmax(sizes)))
    corners = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]]
    )
    coordinates, inverse = np.unique(
        (voxels[:, None, :] + corners).reshape(-1, 3), axis=0, return_inverse=True
    )
    node_ids = inverse.reshape(-1, 8)
    pattern = np.array(
        [[0, 1, 3, 7], [0, 3, 2, 7], [0, 2, 6, 7], [0, 6, 4, 7], [0, 4, 5, 7], [0, 5, 1, 7]]
    )
    elements = node_ids[:, pattern].reshape(-1, 4)
    return (
        coordinates * spacing + low,
        elements,
        dict(
            counts=counts.tolist(),
            spacing_m=spacing.tolist(),
            components=int(components),
            retained_voxels=len(voxels),
            discarded_voxels=int(inside.sum() - len(voxels)),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(
            "runs/asset-candidates/scanned-room-toys-source-v2/"
            "Lovable_Huggable_Cuddly_Boutique_Teddy_Bear_Beige"
        ),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/teddy-soft-volume-v3")
    )
    parser.add_argument("--pitch", type=float, default=0.015)
    parser.add_argument("--regular-grid", action="store_true")
    args = parser.parse_args()
    if not 0.008 <= args.pitch <= 0.025:
        raise ValueError("Choose a declared physical resolution between 8 and 25 mm.")
    if args.output.exists():
        raise ValueError("Use a fresh soft-body candidate directory.")
    source = args.source.resolve()
    manifest = json.loads((source / "manifest.json").read_text())
    for name, expected in manifest["files"].items():
        if (
            Path(name).name != name
            or hashlib.sha256((source / name).read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Original source bytes changed: " + name)
    visual = trimesh.load_mesh(source / "model.obj", process=False, skip_materials=True)
    if visual.visual.uv is None or len(visual.visual.uv) != len(visual.vertices):
        raise ValueError("The full source skin requires its original UVs.")
    welded = visual.copy()
    welded.merge_vertices(merge_tex=True, merge_norm=True)
    components = welded.split(only_watertight=False)
    solid = max(components, key=lambda part: len(part.faces))
    if not solid.is_watertight or not solid.is_winding_consistent or solid.volume <= 0:
        raise ValueError("The main source component must enclose a consistently wound volume.")
    grid_info = None
    if args.regular_grid:
        nodes, elements, grid_info = regular_source_tets(solid, args.pitch)
        component_count, zero_margin = grid_info["components"], 0.0
        print(
            json.dumps(
                dict(
                    stage="regular_volume",
                    **grid_info,
                    nodes=len(nodes),
                    tetrahedra=len(elements),
                    recording=False,
                )
            ),
            flush=True,
        )
    else:
        # Sampling the signed source distance avoids thickening every surface
        # voxel and filling the scan's small spaces into an oversized solid.
        low, high = solid.bounds
        origin = np.floor(low / args.pitch) * args.pitch - args.pitch
        counts = np.ceil((high - origin) / args.pitch).astype(int) + 2
        grid = np.stack(np.meshgrid(*[np.arange(n) for n in counts], indexing="ij"), axis=-1)
        samples = grid.reshape(-1, 3) * args.pitch + origin
        distance = trimesh.proximity.signed_distance(solid, samples).reshape(tuple(counts))
        zero_margin = args.pitch * 0.02
        near_zero = abs(distance) < zero_margin
        distance[near_zero] = np.where(distance[near_zero] < 0, -zero_margin, zero_margin)
        vertices, faces, _, _ = marching_cubes(
            distance, level=0, spacing=(args.pitch,) * 3, allow_degenerate=False
        )
        boundary = trimesh.Trimesh(vertices=vertices + origin, faces=faces, process=True)
        boundary.fix_normals()
        physical_components = boundary.split(only_watertight=True)
        boundary = max(physical_components, key=lambda part: abs(part.volume))
        print(
            json.dumps(
                dict(
                    stage="physical_boundary",
                    components=len(physical_components),
                    source_volume_m3=float(solid.volume),
                    contact_volume_m3=float(boundary.volume),
                    faces=len(boundary.faces),
                    recording=False,
                )
            ),
            flush=True,
        )
        # The regularized contact boundary alone is tetrahedralized. This does not
        # touch the full visual mesh or texture.
        generator = tetgen.TetGen(np.asarray(boundary.vertices), np.asarray(boundary.faces))
        nodes, elements, _, _ = generator.tetrahedralize(
            order=1,
            minratio=2,
            fixedvolume=True,
            maxvolume=args.pitch**3 / 2,
            nobisect=True,
            steinerleft=512,
            quiet=True,
        )
        component_count = len(physical_components)
    tetra = nodes[elements]
    edges = np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1))
    determinant = np.linalg.det(edges)
    if np.any(abs(determinant) < 1e-15):
        raise ValueError(
            f"The contact mesh contains degenerate tetrahedra: min determinant {abs(determinant).min():.9g}"
        )
    inverse = np.linalg.inv(edges)
    centers = tetra.mean(1)
    tree = cKDTree(centers)
    bindings, weights = [], []
    for first in range(0, len(visual.vertices), 2048):
        points = visual.vertices[first : first + 2048]
        distances, ids = tree.query(points, k=min(16, len(elements)))
        relative = points[:, None, :] - tetra[ids, 3]
        first_three = np.einsum("nkij,nkj->nki", inverse[ids], relative)
        bary = np.concatenate((first_three, 1 - first_three.sum(2, keepdims=True)), axis=2)
        score = np.maximum(-bary, 0).sum(2) + distances * 1e-3
        chosen = np.argmin(score, axis=1)
        rows = np.arange(len(points))
        bindings.append(elements[ids[rows, chosen]])
        weights.append(bary[rows, chosen])
    bindings, weights = np.concatenate(bindings), np.concatenate(weights)
    assert np.allclose(weights.sum(1), 1, atol=1e-12)
    reconstructed = (nodes[bindings] * weights[:, :, None]).sum(1)
    error = float(np.max(np.linalg.norm(reconstructed - visual.vertices, axis=1)))
    assert error < 1e-10
    # Keep the original visual rest positions, while bounding the response of
    # fur/detail outside the approximate physical surface to nearby motion.
    fallback = np.maximum(-weights, 0).sum(1) > 0.25
    distances, nearest = cKDTree(nodes).query(visual.vertices[fallback], k=4)
    bounded = 1 / np.maximum(distances, 1e-8) ** 2
    bounded /= bounded.sum(1, keepdims=True)
    bindings[fallback], weights[fallback] = nearest, bounded
    args.output.mkdir(parents=True)
    np.savez_compressed(args.output / "physics.npz", nodes=nodes, elements=elements)
    np.savez_compressed(
        args.output / "skin.npz",
        vertices=visual.vertices,
        faces=visual.faces,
        uv=visual.visual.uv,
        node_ids=bindings,
        weights=weights,
    )
    receipt = dict(
        source_asset=manifest["asset"],
        source_folder=str(source),
        source_manifest_sha256=hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest(),
        license=manifest["license"],
        original_source_url=manifest["original_source_url"],
        visual_faces=len(visual.faces),
        visual_vertices=len(visual.vertices),
        geometry_decimated=False,
        texture_size=manifest["texture_size"],
        physical_proxy=(
            "Centre-contained regular tetrahedral grid; separate from full visual skin"
            if args.regular_grid
            else "Sampled source signed-distance boundary + native TetGen tetrahedra; separate from full visual skin"
        ),
        physical_pitch_m=args.pitch,
        physical_sdf_zero_margin_m=zero_margin,
        physical_boundary_components=component_count,
        physical_grid_info=grid_info,
        nodes=len(nodes),
        tetrahedra=len(elements),
        original_main_volume_m3=float(solid.volume),
        physical_volume_m3=float(abs(determinant).sum() / 6),
        excluded_physics_flake_faces=sum(len(p.faces) for p in components if p is not solid),
        visual_flakes_retained=True,
        skin_affine_reconstruction_max_error_before_bounded_bind_m=error,
        original_visual_rest_vertices_retained=True,
        bounded_visual_binding_vertices=int(fallback.sum()),
        physical_steiner_budget=0 if args.regular_grid else 512,
        skin_min_barycentric_weight=float(weights.min()),
        skin_max_extrapolation_weight=float(np.maximum(-weights, 0).sum(1).max()),
        tetgen_version=None if args.regular_grid else tetgen.version("tetgen"),
        native_material_qualified=False,
        physical_calibration=False,
        recording=False,
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in args.output.iterdir()},
    )
    (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
