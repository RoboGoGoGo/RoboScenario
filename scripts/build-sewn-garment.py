#!/usr/bin/env python3
"""Author one sewn tee asset from a CAD cutting pattern; no episode generation.

Requires only the separate garment-authoring Gmsh/Numpy environment. Neither
Gmsh nor its GUI dependencies are added to a simulation or package runtime.
"""

import argparse
import hashlib
import json
from pathlib import Path

import gmsh
import numpy as np


def on_segment(points, a, b):
    points, a, b = np.asarray(points), np.asarray(a), np.asarray(b)
    delta = b - a
    cross = delta[0] * (points[:, 1] - a[1]) - delta[1] * (points[:, 0] - a[0])
    dot = (points - a) @ delta
    return bool(
        (abs(cross) < 1e-8).all() and (dot >= -1e-8).all() and (dot <= delta @ delta + 1e-8).all()
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--spacing", type=float, default=0.025)
    args = parser.parse_args()
    if not 0.015 <= args.spacing <= 0.04:
        raise ValueError("Choose declared garment mesh spacing")
    args.output.mkdir(parents=True, exist_ok=False)
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("authored-cotton-tee")
        coords = [
            (-0.24, -0.36),
            (0.24, -0.36),
            (0.25, 0.08),
            (0.40, 0.04),
            (0.44, 0.20),
            (0.21, 0.29),
            (0.085, 0.29),
            (0, 0.205),
            (-0.085, 0.29),
            (-0.21, 0.29),
            (-0.44, 0.20),
            (-0.40, 0.04),
            (-0.25, 0.08),
        ]
        points = [
            gmsh.model.geo.addPoint(x, y, 0, 0.012 if i in (6, 7, 8) else args.spacing)
            for i, (x, y) in enumerate(coords)
        ]
        center = gmsh.model.geo.addPoint(0, 0.29, 0)
        curves = []
        for i in range(len(points)):
            end = points[(i + 1) % len(points)]
            curves.append(
                gmsh.model.geo.addCircleArc(points[i], center, end)
                if i in (6, 7)
                else gmsh.model.geo.addLine(points[i], end)
            )
        loop = gmsh.model.geo.addCurveLoop(curves)
        gmsh.model.geo.addPlaneSurface([loop])
        gmsh.model.geo.synchronize()
        gmsh.option.setNumber("Mesh.MeshSizeMin", 0.008)
        gmsh.option.setNumber("Mesh.MeshSizeMax", args.spacing)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.model.mesh.generate(2)
        gmsh.write(str(args.output / "cutting-pattern.geo_unrolled"))
        gmsh.write(str(args.output / "cutting-pattern.msh"))
        tags, coordinates, _ = gmsh.model.mesh.getNodes()
        lookup = {
            int(tag): position
            for tag, position in zip(tags, np.asarray(coordinates).reshape(-1, 3))
        }
        types, _, elements = gmsh.model.mesh.getElements(2)
        if list(types) != [2]:
            raise ValueError("Garment requires first-order triangular surface elements")
        raw = np.asarray(elements[0]).reshape(-1, 3)
        used = np.unique(raw)
        index = {int(tag): i for i, tag in enumerate(used)}
        xy = np.array([lookup[int(tag)][:2] for tag in used])
        faces = np.array([[index[int(tag)] for tag in face] for face in raw], dtype=int)
        signed = np.cross(xy[faces[:, 1]] - xy[faces[:, 0]], xy[faces[:, 2]] - xy[faces[:, 0]])
        negative = signed < 0
        faces[negative] = faces[negative][:, [0, 2, 1]]
        area = abs(signed) / 2
        edge_map = {}
        for a, b, c in faces:
            for edge in ((a, b), (b, c), (c, a)):
                edge_map.setdefault(tuple(sorted(edge)), []).append(edge)
        boundary = np.array([owners[0] for owners in edge_map.values() if len(owners) == 1])
        if any(len(owners) > 2 for owners in edge_map.values()):
            raise ValueError("Nonmanifold cutting-pattern mesh")
        labels = []
        for edge in boundary:
            pair = xy[edge]
            if on_segment(pair, (-0.24, -0.36), (0.24, -0.36)):
                label = "waist"
            elif on_segment(pair, (0.40, 0.04), (0.44, 0.20)):
                label = "right-cuff"
            elif on_segment(pair, (-0.44, 0.20), (-0.40, 0.04)):
                label = "left-cuff"
            elif np.allclose(np.linalg.norm(pair - [0, 0.29], axis=1), 0.085, atol=1e-8):
                label = "neck"
            else:
                label = "seam"
            labels.append(label)
        if set(labels) != {"waist", "right-cuff", "left-cuff", "neck", "seam"}:
            raise ValueError("Preserve all four real openings and seam boundaries")
        seam = np.unique(boundary[np.array(labels) == "seam"])
        # Permanently stitched boundaries share nodes. All garment nodes remain
        # unpinned in space; no robot or fixture attachment is introduced.
        vertices = np.c_[xy, np.full(len(xy), 0.005)]
        vertices[seam, 2] = 0
        back = np.arange(len(xy))
        free = np.setdiff1d(np.arange(len(xy)), seam)
        back[free] = len(vertices) + np.arange(len(free))
        vertices = np.r_[vertices, np.c_[xy[free], np.full(len(free), -0.005)]]
        triangles = np.r_[faces, back[faces[:, [0, 2, 1]]]]
        areal_density = 0.2
        masses = np.zeros(len(vertices))
        for ids in (faces, back[faces]):
            for corner in range(3):
                np.add.at(masses, ids[:, corner], area * areal_density / 3)
        uv = np.r_[xy, xy[free]]
        uv = (uv - [-0.44, -0.36]) / [0.88, 0.65]
        all_edges = {}
        for a, b, c in triangles:
            for edge in ((a, b), (b, c), (c, a)):
                all_edges.setdefault(tuple(sorted(edge)), []).append(edge)
        open_edges = np.array([owners[0] for owners in all_edges.values() if len(owners) == 1])
        adjacency = {}
        for a, b in open_edges:
            adjacency.setdefault(int(a), set()).add(int(b))
            adjacency.setdefault(int(b), set()).add(int(a))
        if any(len(neighbors) != 2 for neighbors in adjacency.values()):
            raise ValueError("Garment openings must be closed manifold boundary loops")
        remaining = set(adjacency)
        loops = []
        while remaining:
            component = set()
            pending = [next(iter(remaining))]
            while pending:
                node = pending.pop()
                if node in component:
                    continue
                component.add(node)
                pending.extend(adjacency[node] - component)
            remaining -= component
            loops.append(sorted(component))
        if len(loops) != 4 or any(len(v) > 2 for v in all_edges.values()):
            raise ValueError("Sewn garment must have exactly four manifold openings")
        if not np.all(masses > 0) or not np.isclose(masses.sum(), 2 * area.sum() * areal_density):
            raise ValueError("Area-lumped garment mass does not close")
        np.savez(
            args.output / "garment.npz",
            vertices_m=vertices,
            triangles=triangles,
            texcoord=uv,
            vertex_mass_kg=masses,
            front_panel_vertices_m=xy,
            front_panel_triangles=faces,
            seam_vertices=seam,
            boundary_edges=boundary,
            boundary_labels=np.asarray(labels),
        )
        source = Path(__file__).resolve()
        receipt = dict(
            format="roboscenario-sewn-garment-v1",
            asset="cotton-tee",
            authoring="Authored two-panel CAD cutting pattern with permanent shared-node seams",
            authoring_tool=dict(name="Gmsh", version=gmsh.__version__, runtime_dependency=False),
            units="m",
            vertices=len(vertices),
            triangles=len(triangles),
            panel_area_m2=float(area.sum()),
            fabric_area_m2=float(2 * area.sum()),
            authored_areal_density_kg_m2=areal_density,
            mass_kg=float(masses.sum()),
            openings=4,
            opening_names=["neck", "left-cuff", "right-cuff", "waist"],
            seam_nodes=len(seam),
            pinned_nodes=0,
            physical_material_calibrated=False,
            native_physics_qualified=False,
            current_room_promoted=False,
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            files={
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(args.output.iterdir())
                if p.is_file()
            },
            recording=False,
            generated_episodes=0,
        )
        (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt), flush=True)
    finally:
        gmsh.finalize()


if __name__ == "__main__":
    main()
