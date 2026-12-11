"""Prepare full-source storage links with cavity-preserving native contacts.

Visual resources are copied unchanged. Closed concave components use CoACD;
open nonconvex surfaces use convex planar patches extruded by one millimeter.
Contact preparation does not qualify a mechanism or robot manipulation.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import coacd
import numpy as np
import trimesh
from scipy.spatial import ConvexHull

from roboscenario.scene_bundle import verify_manifest


def surface_samples(mesh, maximum=1800):
    points = np.vstack((mesh.vertices, mesh.triangles_center))
    if len(points) > maximum:
        points = points[np.linspace(0, len(points) - 1, maximum).astype(int)]
    return points


def hull_overreach(hull, source):
    samples = surface_samples(hull)
    distances = trimesh.proximity.closest_point(source, samples)[1]
    if source.is_watertight:
        distances[source.contains(samples)] = 0
    return float(distances.max(initial=0))


def patch_prisms(mesh, half_thickness):
    """Merge only convex coplanar facets: holes cannot become invisible caps."""
    facets = list(mesh.facets)
    used = {i for group in facets for i in group}
    facets.extend(np.array([i]) for i in range(len(mesh.faces)) if i not in used)
    for group in facets:
        points = mesh.vertices[np.unique(mesh.faces[group])]
        normal = mesh.face_normals[group[0]]
        if np.linalg.norm(normal) < 0.9:
            continue
        x = points[np.argmax(np.linalg.norm(points - points[0], axis=1))] - points[0]
        if np.linalg.norm(x) < 1e-10:
            continue
        x /= np.linalg.norm(x)
        y = np.cross(normal, x)
        projected = np.column_stack((points @ x, points @ y))
        hull = ConvexHull(projected)
        area = float(mesh.area_faces[group].sum())
        offset = points @ normal
        if hull.volume > area * 1.00001 + 1e-10 or np.ptp(offset) > 1e-6:
            # Concave or perforated patches retain their source triangulation.
            groups = [mesh.vertices[mesh.faces[i]] for i in group]
        else:
            groups = [points[hull.vertices]]
        for polygon in groups:
            points = np.vstack(
                (polygon + half_thickness * normal, polygon - half_thickness * normal)
            )
            yield trimesh.Trimesh(vertices=points, process=False).convex_hull


def contacts(mesh, *, half_thickness, overreach_limit):
    physical = mesh.copy()
    physical.merge_vertices(merge_tex=True, merge_norm=True)
    physical.update_faces(physical.nondegenerate_faces())
    physical.remove_unreferenced_vertices()
    output, report = [], []
    for index, part in enumerate(physical.split(only_watertight=False)):
        if len(part.faces) < 2 or part.area < 1e-12:
            continue
        try:
            envelope = part.convex_hull
        except Exception:
            envelope = None
        error = hull_overreach(envelope, part) if envelope is not None else float("inf")
        if envelope is not None and error <= overreach_limit:
            pieces, method = [envelope], "sample-checked convex component"
        elif part.is_watertight and abs(part.volume) > 1e-10:
            for threshold in (0.02, 0.015, 0.01, 0.0075):
                raw = coacd.run_coacd(
                    coacd.Mesh(part.vertices, part.faces),
                    threshold=threshold,
                    max_convex_hull=-1,
                    preprocess_mode="off",
                    resolution=1500,
                    mcts_nodes=12,
                    mcts_iterations=40,
                    seed=37,
                )
                pieces = [trimesh.Trimesh(v, f, process=False) for v, f in raw]
                error = max(hull_overreach(p, part) for p in pieces)
                if error <= overreach_limit:
                    break
            else:
                pieces = list(patch_prisms(part, half_thickness))
                threshold = None
            method = (
                "sample-checked CoACD closed component"
                if threshold
                else "convex planar surface prisms"
            )
        else:
            pieces = list(patch_prisms(part, half_thickness))
            method = "convex planar surface prisms"
        if not pieces:
            raise ValueError("A source surface has no physical representation")
        if len(pieces) > 800:
            raise ValueError("Contact component exceeds the interactive piece budget")
        output.extend(pieces)
        report.append(
            dict(
                component=index,
                source_faces=len(part.faces),
                method=method,
                pieces=len(pieces),
                hull_sample_overreach_m=error if np.isfinite(error) else None,
            )
        )
    return output, report


def bindings(slug, parts, layout):
    nodes = {n["name"]: n for n in layout["nodes"]}
    result = []
    for part in parts:
        source = part["source_node"]
        joint = None
        if slug == "drawer_cabinet" and "_drawer_" in source:
            number = int(source.rsplit("_", 1)[1])
            link = {1: "top", 2: "middle-upper", 3: "middle-lower", 4: "bottom"}[number]
            joint = dict(
                type="slide",
                axis=[0, -1, 0],
                range=[0, 0.30],
                ref=0.0,
                damping=8.0,
                frictionloss=1.2,
                mass_kg=2.3,
            )
        elif slug == "painted_wooden_cabinet" and "_door_" in source:
            side = -1 if source.endswith("01") else 1
            link = "door-left" if side < 0 else "door-right"
            q = nodes[source].get("rotation", [0, 0, 0, 1])
            angle = 2 * np.arctan2(q[1], q[3]) * side
            joint = dict(
                type="hinge",
                axis=[0, 0, side],
                range=[0, float(np.deg2rad(100))],
                ref=float(angle),
                damping=0.7,
                frictionloss=0.12,
                mass_kg=1.8,
            )
        elif slug == "painted_wooden_cabinet" and "_drawer_" in source:
            link = "drawer-left" if source.endswith("01") else "drawer-right"
            opening = float(nodes[source]["translation"][2] - 0.235148087143898)
            joint = dict(
                type="slide",
                axis=[0, -1, 0],
                range=[0, 0.28],
                ref=opening,
                damping=8.0,
                frictionloss=1.0,
                mass_kg=1.5,
            )
        else:
            link = "carcass"
        result.append(
            dict(
                id=link,
                source_node=source,
                part=part["mesh"],
                pivot_m=part["source_node_origin_m"],
                joint=joint,
            )
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asset", choices=("drawer_cabinet", "painted_wooden_cabinet"), required=True
    )
    parser.add_argument(
        "--source-root", type=Path, default=Path("runs/asset-candidates/storage-source-v1")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source_root / args.asset
    manifest = verify_manifest(source)
    args.output.mkdir(parents=True, exist_ok=False)
    for filename in manifest["files"]:
        shutil.copyfile(source / filename, args.output / filename)
    layout = json.loads((source / "source-layout.json").read_text())
    links = bindings(args.asset, manifest["parts"], layout)
    all_contacts = []
    for link in links:
        mesh = trimesh.load(source / link["part"], force="mesh", process=False)
        hulls, report = contacts(mesh, half_thickness=0.001, overreach_limit=0.003)
        paths = []
        for i, hull in enumerate(hulls):
            if not hull.is_watertight or abs(hull.volume) < 1e-15:
                raise ValueError("Native storage contacts require positive-volume convex pieces")
            name = f"{link['id']}-contact-{i:04}.obj"
            hull.export(args.output / name)
            paths.append(name)
        link["collision_meshes"] = paths
        link["contact_preparation"] = report
        low, high = mesh.bounds
        link["bounds_m"] = mesh.bounds.tolist()
        query = np.array([(low[0] + high[0]) / 2, low[1], high[2] - 0.025])
        link["handle_point_m"] = trimesh.proximity.closest_point(mesh, query[None])[0][0].tolist()
        all_contacts.extend(paths)
        print(
            json.dumps(
                dict(
                    asset=args.asset,
                    link=link["id"],
                    source_faces=len(mesh.faces),
                    contacts=len(paths),
                )
            ),
            flush=True,
        )
    manifest.update(
        format="roboscenario-storage-mechanism-v1",
        links=links,
        collision_meshes=all_contacts,
        collision_method="component solids and convex planar surface prisms",
        contact_half_thickness_m=0.001,
        convex_component_sample_limit_m=0.003,
        source_manifest_sha256=hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest(),
        mechanisms_calibrated=False,
        native_mechanism_qualified=False,
        robot_manipulation_qualified=False,
        reference_pose="Original source pose; native joint ref records authored door angles and drawer opening",
        mass_inertia_assumption="Authored link masses; box-envelope inertia about the source bounds center",
        surface_distance_bound_certified=False,
        recording=False,
    )
    manifest["files"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in args.output.iterdir()
        if p.is_file()
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
