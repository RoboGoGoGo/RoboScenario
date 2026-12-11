"""Repair only pillow physics volumes with pinned WildMeshing; keep source visuals.

The authored source surfaces intersect themselves, so watertight topology alone
does not define a clean collision volume. Preserve the original appearance and
construct a separately measured, epsilon-bounded physical approximation.
"""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import trimesh
import wildmeshing as wm


def split_vertex_fans(surface):
    """Separate point-touching closed shells without moving their geometry."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    faces = surface.faces.copy()
    vertices = surface.vertices.tolist()
    splits = 0
    for vertex in range(len(surface.vertices)):
        incident = np.flatnonzero(np.any(faces == vertex, axis=1))
        if len(incident) < 2:
            continue
        neighbors = {}
        for local, face in enumerate(faces[incident]):
            for other in face[face != vertex]:
                neighbors.setdefault(int(other), []).append(local)
        pairs = [(a, b) for group in neighbors.values() for a in group for b in group]
        rows, columns = np.asarray(pairs).T
        graph = coo_matrix((np.ones(len(pairs)), (rows, columns)), shape=(len(incident),) * 2)
        count, labels = connected_components(graph, directed=False)
        for component in range(1, count):
            selected = incident[labels == component]
            replacement = len(vertices)
            vertices.append(vertices[vertex].copy())
            block = faces[selected].copy()
            block[block == vertex] = replacement
            faces[selected] = block
            splits += 1
    result = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    result.fix_normals(multibody=True)
    return result, splits


def physical_boundary(volume):
    nodes = np.asarray(volume["V"])
    elements = np.asarray(volume["cells"]["tetrahedron"]["connectivity"])
    faces = elements[:, [[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]]].reshape(-1, 3)
    _, first, counts = np.unique(
        np.sort(faces, axis=1), axis=0, return_index=True, return_counts=True
    )
    surface = trimesh.Trimesh(vertices=nodes, faces=faces[first[counts == 1]], process=False)
    surface.remove_unreferenced_vertices()
    surface.fix_normals(multibody=True)
    return surface


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path("runs/asset-candidates/individual-room-pillows-v3")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/pillow-repaired-volume-v1")
    )
    parser.add_argument(
        "--asset", choices=("throw_pillow_01", "throw_pillow_02"), default="throw_pillow_01"
    )
    args = parser.parse_args()
    source = (args.source / args.asset).resolve()
    target = (args.output / args.asset).resolve()
    target.mkdir(parents=True, exist_ok=False)
    original = source / "model.obj"
    manifest = json.loads((source / "manifest.json").read_text())
    if hashlib.sha256(original.read_bytes()).hexdigest() != manifest["files"]["model.obj"]:
        raise ValueError("Original pillow geometry changed.")
    options = dict(
        input=["pillow"],
        filter="tracked",
        eps_rel=0.001,
        length_rel=0.05,
        stop_energy=20,
        max_iterations=20,
        num_threads=0,
        DEBUG_hausdorff=True,
        write_vtu=False,
    )
    mesh = wm.read_mesh(str(original))
    # Isolate any diagnostic exports made by the native mesher itself.
    os.chdir(target)
    started = time.monotonic()
    outputs, report = wm.tetwild(options, {"pillow": mesh})
    volume = outputs["mesh"]
    wm.write_mesh(str(target / "raw-volume.msh"), volume)
    (target / "mesher-report.json").write_text(json.dumps(report, indent=2) + "\n")
    surface = physical_boundary(volume)
    repair = None
    if not surface.is_watertight:
        # TetWild diagnostic attributes are not SimWild attributes. Passing them
        # through makes the pinned native reader request incompatible fields.
        count = len(volume["cells"]["tetrahedron"]["connectivity"])
        tagged = {
            "V": volume["V"],
            "cells": {
                "tetrahedron": {
                    "connectivity": volume["cells"]["tetrahedron"]["connectivity"],
                    "attributes": {
                        "tags": {
                            "values": np.ones((count, 1), dtype=np.uint8),
                            "labels": ["pillow"],
                        }
                    },
                }
            },
        }
        outputs, repair = wm.manifold_extraction(
            dict(
                input="pillow",
                tag_selection="pillow",
                fill_tags=[],
                radius=0.0005,
                save_vtu=False,
                write_surface=False,
            ),
            {"pillow": tagged},
        )
        repaired = outputs["mesh"]
        block = repaired["cells"]["tetrahedron"]
        tags = block["attributes"]["tags"]
        selected = tags["values"][:, tags["labels"].index("pillow")] > 0
        volume = {
            "V": repaired["V"],
            "cells": {"tetrahedron": {"connectivity": block["connectivity"][selected]}},
        }
        wm.write_mesh(str(target / "manifold-volume.msh"), volume)
        (target / "manifold-report.json").write_text(json.dumps(repair, indent=2) + "\n")
        surface = physical_boundary(volume)
    surface, split_vertices = split_vertex_fans(surface)
    nodes = np.asarray(volume["V"])
    elements = np.asarray(volume["cells"]["tetrahedron"]["connectivity"])
    tetra = nodes[elements]
    determinants = np.linalg.det(np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1)))
    if not np.isfinite(nodes).all() or np.any(abs(determinants) < 1e-16):
        raise ValueError("The repaired physical volume contains degenerate geometry.")
    if not surface.is_watertight:
        raise ValueError("The repaired physical boundary must enclose its volume.")
    surface.export(target / "physical-boundary.obj")
    np.savez_compressed(target / "physical-volume.npz", nodes=nodes, elements=elements)
    receipt = dict(
        asset=args.asset,
        source_manifest_sha256=hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest(),
        source_visual_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
        mesher="WildMeshing 2.0.0",
        options=options,
        manifold_repair_applied=repair is not None,
        manifold_repair_radius_m=0.0005 if repair is not None else 0,
        boundary_point_fans_split=split_vertices,
        nodes=len(nodes),
        tetrahedra=len(elements),
        physical_boundary_triangles=len(surface.faces),
        physical_volume_m3=float(abs(determinants).sum() / 6),
        wall_seconds=time.monotonic() - started,
        original_visual_geometry_modified=False,
        native_contact_qualified=False,
        recording=False,
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()},
    )
    (target / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
