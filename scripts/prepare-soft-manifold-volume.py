"""Prepare a separately measured solid for soft contact; retain every visual face."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import trimesh
import wildmeshing as wm
from scipy.spatial import cKDTree

from roboscenario.tetra_geometry import signed_tet_determinants


def unpack_volume(volume):
    nodes = np.asarray(volume["V"])
    elements = np.asarray(volume["cells"]["tetrahedron"]["connectivity"], dtype=np.int64)
    used, inverse = np.unique(elements, return_inverse=True)
    nodes, elements = nodes[used], inverse.reshape(-1, 4)
    faces = np.concatenate([elements[:, i] for i in [(0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)]])
    _, ids, counts = np.unique(
        np.sort(faces, axis=1), axis=0, return_index=True, return_counts=True
    )
    surface = trimesh.Trimesh(nodes, faces[ids[counts == 1]], process=False)
    return nodes, elements, surface, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--relative-error", type=float, default=0.001)
    parser.add_argument("--parent-volume", type=Path)
    parser.add_argument("--surface", type=Path)
    args = parser.parse_args()
    if not 0.0005 <= args.relative_error <= 0.005:
        raise ValueError("Choose an explicit physical surface approximation bound.")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    parent = root / "runs/asset-candidates/teddy-soft-regular-grid-v1"
    manifest = json.loads((parent / "manifest.json").read_text())
    for name, expected in manifest["files"].items():
        if hashlib.sha256((parent / name).read_bytes()).hexdigest() != expected:
            raise ValueError("The original physical/visual source changed.")
    with np.load(parent / "skin.npz", allow_pickle=False) as arrays:
        skin = {k: arrays[k].copy() for k in arrays.files}
    visual = trimesh.Trimesh(skin["vertices"], skin["faces"], process=True)
    solid = max(visual.split(only_watertight=False), key=lambda part: len(part.faces))
    solid.fix_normals()
    if not solid.is_watertight or solid.volume <= 0:
        raise ValueError("The original principal scan surface must enclose a positive volume.")
    input_surface = solid
    input_parent = None
    input_surface_path = args.surface.resolve() if args.surface else None
    if args.surface:
        if args.parent_volume:
            raise ValueError(
                "Choose either a prepared physical surface or an existing volume boundary."
            )
        input_surface = trimesh.load_mesh(input_surface_path, process=True)
        input_surface.fix_normals()
        if not input_surface.is_watertight or input_surface.volume <= 0:
            raise ValueError("The prepared physical surface must enclose a positive volume.")
    if args.parent_volume:
        input_parent = args.parent_volume.resolve()
        with np.load(input_parent / "physics.npz", allow_pickle=False) as arrays:
            _, _, input_surface, _ = unpack_volume(
                {
                    "V": arrays["nodes"],
                    "cells": {"tetrahedron": {"connectivity": arrays["elements"]}},
                }
            )
        input_surface.remove_unreferenced_vertices()
        input_surface.fix_normals()
        if not input_surface.is_watertight:
            raise ValueError("The selected physical parent surface must be watertight.")
    input_surface.export(out / "source-main.obj")
    options = dict(
        input=["teddy"],
        filter="tracked",
        eps_rel=args.relative_error,
        length_rel=0.035,
        stop_energy=15,
        max_iterations=25,
        num_threads=4,
        DEBUG_hausdorff=True,
        write_vtu=False,
    )
    started = time.monotonic()
    mesh = wm.read_mesh(str(out / "source-main.obj"))
    os.chdir(out)
    print(
        json.dumps(
            dict(stage="native-volume-meshing", source_faces=len(solid.faces), options=options)
        ),
        flush=True,
    )
    outputs, report = wm.tetwild(options, {"teddy": mesh})
    volume = outputs["mesh"]
    wm.write_mesh(str(out / "native-volume.msh"), volume)
    (out / "mesher-report.json").write_text(json.dumps(report, indent=2) + "\n")
    nodes, elements, surface, counts = unpack_volume(volume)
    repaired = False
    if not surface.is_watertight:
        block = volume["cells"]["tetrahedron"]["connectivity"]
        tagged = {
            "V": volume["V"],
            "cells": {
                "tetrahedron": {
                    "connectivity": block,
                    "attributes": {
                        "tags": {
                            "values": np.ones((len(block), 1), dtype=np.uint8),
                            "labels": ["teddy"],
                        }
                    },
                }
            },
        }
        repaired_outputs, repair_report = wm.manifold_extraction(
            dict(
                input="teddy",
                tag_selection="teddy",
                fill_tags=[],
                radius=0.0005,
                save_vtu=False,
                write_surface=False,
            ),
            {"teddy": tagged},
        )
        result = repaired_outputs["mesh"]
        tets = result["cells"]["tetrahedron"]
        tags = tets["attributes"]["tags"]
        selected = tags["values"][:, tags["labels"].index("teddy")] > 0
        volume = {
            "V": result["V"],
            "cells": {"tetrahedron": {"connectivity": tets["connectivity"][selected]}},
        }
        wm.write_mesh(str(out / "manifold-volume.msh"), volume)
        (out / "manifold-report.json").write_text(json.dumps(repair_report, indent=2) + "\n")
        nodes, elements, surface, counts = unpack_volume(volume)
        repaired = True
    tetra = nodes[elements]
    det = signed_tet_determinants(tetra)
    edges = np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1))
    singular = np.linalg.svd(edges, compute_uv=False)
    condition = singular[:, 0] / singular[:, -1]
    if (
        not surface.is_watertight
        or counts.max() > 2
        or condition.max() > 50
        or singular[:, -1].min() < 0.0002
    ):
        diagnostic = dict(
            stage="rejected-native-volume",
            watertight=bool(surface.is_watertight),
            maximum_rest_condition=float(condition.max()),
            minimum_rest_singular_m=float(singular[:, -1].min()),
            nodes=len(nodes),
            tetrahedra=len(elements),
            native_material_qualified=False,
        )
        (out / "rejected.json").write_text(json.dumps(diagnostic, indent=2) + "\n")
        raise ValueError(
            "The prepared solid did not meet topology and cell-conditioning limits: "
            + str(diagnostic)
        )
    inverse_edges = np.linalg.inv(edges)
    centers = tetra.mean(1)
    tree = cKDTree(centers)
    bindings = []
    weights = []
    for first in range(0, len(skin["vertices"]), 1024):
        points = skin["vertices"][first : first + 1024]
        distance, near = tree.query(points, k=min(24, len(elements)))
        relative = points[:, None, :] - tetra[near, 3]
        initial = np.einsum("nkij,nkj->nki", inverse_edges[near], relative)
        bary = np.concatenate((initial, 1 - initial.sum(2, keepdims=True)), axis=2)
        chosen = np.argmin(np.maximum(-bary, 0).sum(2) + distance * 1e-3, axis=1)
        rows = np.arange(len(points))
        bindings.append(elements[near[rows, chosen]])
        weights.append(bary[rows, chosen])
    bindings, weights = np.concatenate(bindings), np.concatenate(weights)
    fallback = np.maximum(-weights, 0).sum(1) > 0.25
    distance, near = cKDTree(nodes).query(skin["vertices"][fallback], k=4)
    positive = 1 / np.maximum(distance, 1e-8) ** 2
    positive /= positive.sum(1, keepdims=True)
    bindings[fallback], weights[fallback] = near, positive
    skin["node_ids"], skin["weights"] = bindings, weights
    np.savez_compressed(out / "physics.npz", nodes=nodes, elements=elements)
    np.savez_compressed(out / "skin.npz", **skin)
    rng = np.random.default_rng(37)
    source_points = trimesh.sample.sample_surface(solid, 6000, seed=rng)[0]
    surface_points = trimesh.sample.sample_surface(surface, 6000, seed=rng)[0]
    distances = []
    for query, target in ((source_points, surface), (surface_points, solid)):
        values = []
        for first in range(0, len(query), 512):
            values.extend(trimesh.proximity.closest_point(target, query[first : first + 512])[1])
        distances.append(float(max(values)))
    manifest.update(
        parent_manifest_sha256=hashlib.sha256((parent / "manifest.json").read_bytes()).hexdigest(),
        physical_proxy="WildMeshing tracked principal source surface; separate full original visual skin",
        nodes=len(nodes),
        tetrahedra=len(elements),
        physical_volume_m3=float(abs(det).sum() / 6),
        maximum_rest_shape_condition=float(condition.max()),
        minimum_rest_singular_value_m=float(singular[:, -1].min()),
        physical_boundary_watertight=True,
        maximum_sampled_source_to_physical_m=distances[0],
        maximum_sampled_physical_to_source_m=distances[1],
        mesher_options=options,
        physical_input_parent=str(input_parent) if input_parent else None,
        physical_input_surface=str(input_surface_path) if input_surface_path else None,
        physical_input_surface_sha256=hashlib.sha256(input_surface_path.read_bytes()).hexdigest()
        if input_surface_path
        else None,
        physical_input_parent_manifest_sha256=hashlib.sha256(
            (input_parent / "manifest.json").read_bytes()
        ).hexdigest()
        if input_parent
        else None,
        manifold_extraction_applied=repaired,
        nodal_mass_distribution="uniform-volume-lumped",
        authored_mass_kg=0.24,
        bounded_visual_binding_vertices=int(fallback.sum()),
        skin_min_barycentric_weight=float(weights.min()),
        skin_max_extrapolation_weight=float(np.maximum(-weights, 0).sum(1).max()),
        original_visual_rest_vertices_retained=True,
        geometry_decimated=False,
        native_material_qualified=False,
        physical_calibration=False,
        recording=False,
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob("*.npz")},
        preparation_wall_seconds=time.monotonic() - started,
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                nodes=len(nodes),
                tetrahedra=len(elements),
                maximum_condition=float(condition.max()),
                sampled_surface_distance_m=distances,
                seconds=manifest["preparation_wall_seconds"],
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
