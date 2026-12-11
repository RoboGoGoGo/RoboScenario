"""Independently measure convex pillow contacts against original source surfaces."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import ConvexHull


def closest_distances(mesh,points):
    if not len(points):
        return np.empty(0)
    return np.concatenate([trimesh.proximity.closest_point_naive(mesh,batch)[1]
                           for batch in np.array_split(points,max(1,int(np.ceil(len(points)/32))))])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=Path("runs/asset-candidates/room-pillows-convex-volume-v1"))
    parser.add_argument("--source",type=Path,default=Path("runs/asset-candidates/room-pillows-sdf-v4"))
    parser.add_argument("--output",type=Path,default=Path("runs/source-pillows-convex-geometry-v1"))
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    results,pins = [],{}
    for slug in ("throw_pillow_01","throw_pillow_02"):
        folder = args.assets/slug
        raw = (folder/"manifest.json").read_bytes()
        pins[slug] = hashlib.sha256(raw).hexdigest()
        manifest = json.loads(raw)
        for name,expected in manifest["files"].items():
            if Path(name).name!=name or hashlib.sha256((folder/name).read_bytes()).hexdigest()!=expected:
                raise ValueError("A prepared pillow asset changed: "+name)
        for name in ("model.obj","texture.png","normal.png","metallic-roughness.png"):
            assert (folder/name).read_bytes()==(args.source/slug/name).read_bytes()
        source = trimesh.load_mesh(folder/"model.obj",process=False,skip_materials=True)
        source.merge_vertices(merge_tex=True,merge_norm=True)
        assert source.is_watertight
        hulls = [trimesh.load_mesh(folder/name,process=False,skip_materials=True)
                 for name in manifest["collision_meshes"]]
        assert all(h.is_watertight and h.is_convex and h.volume>0 for h in hulls)
        samples = []
        for hull in hulls:
            edges = hull.vertices[hull.edges_unique].mean(axis=1)
            samples.extend((hull.vertices,hull.triangles_center,edges))
        samples = np.concatenate(samples)
        outside = samples[~source.contains(samples)]
        overreach = closest_distances(source,outside)
        points = np.concatenate((source.vertices,source.triangles_center))
        covered = np.zeros(len(points),dtype=bool)
        for hull in hulls:
            equations = ConvexHull(hull.vertices).equations
            covered |= (points@equations[:,:3].T+equations[:,3]).max(axis=1)<=1e-9
        missing = closest_distances(trimesh.util.concatenate(hulls),points[~covered])
        result = dict(
            asset=slug,source_visual_triangles=len(source.faces),hulls=len(hulls),
            contact_surface_samples=len(samples),sampled_max_contact_overreach_m=float(overreach.max()) if len(overreach) else 0.,
            source_surface_samples=len(points),sampled_source_max_missing_distance_m=float(missing.max()) if len(missing) else 0.,
            repaired_surface_face_upper_bound_m=manifest["maximum_face_upper_bound_m"],
            all_repaired_tetrahedra_retained=manifest["all_repaired_tetrahedra_retained"],
            original_visual_and_maps_byte_exact=True,recording=False,
        )
        result["passed"] = bool(result["sampled_max_contact_overreach_m"]<=.005
                                and result["sampled_source_max_missing_distance_m"]<.001
                                and result["repaired_surface_face_upper_bound_m"]<=.004
                                and result["all_repaired_tetrahedra_retained"])
        print(json.dumps(result),flush=True)
        results.append(result)
        if not result["passed"]:
            raise RuntimeError("The convex source pillow failed its original-surface geometry checks.")
    receipt = dict(passed=True,results=results,asset_manifest_sha256=pins,recording=False,
                   source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   scope="Independent sampled original-surface contact approximation and native-source byte preservation; physical interaction checked separately.")
    (args.output/"qualification.json").write_text(json.dumps(receipt,indent=2)+'\n')


if __name__ == "__main__":
    main()
