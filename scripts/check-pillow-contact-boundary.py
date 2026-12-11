"""Measure rigid pillow contact overreach/coverage against full source surfaces."""

import argparse
import json
from pathlib import Path

import numpy as np
import trimesh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--max-overreach", type=float, default=0.005)
    args = parser.parse_args()
    results = []
    for folder in sorted(args.root.iterdir()):
        manifest = json.loads((folder / "manifest.json").read_text())
        source = trimesh.load_mesh(folder / "model.obj", process=False, skip_materials=True)
        source.merge_vertices(merge_tex=True, merge_norm=True)
        hulls = [
            trimesh.load_mesh(folder / name, process=False, skip_materials=True)
            for name in manifest["collision_meshes"]
        ]
        samples = np.concatenate([np.concatenate((h.vertices, h.triangles_center)) for h in hulls])
        outside = np.maximum(-trimesh.proximity.signed_distance(source, samples), 0)
        union_distances = np.stack(
            [trimesh.proximity.signed_distance(h, source.vertices) for h in hulls]
        ).max(0)
        missing = np.maximum(-union_distances, 0)
        result = dict(
            asset=manifest["asset"],
            source_triangles=len(source.faces),
            hulls=len(hulls),
            sampled_max_contact_overreach_m=float(outside.max()),
            sampled_p95_contact_overreach_m=float(np.quantile(outside, 0.95)),
            sampled_source_max_missing_distance_m=float(missing.max()),
            maximum_overreach_limit_m=args.max_overreach,
            passed=bool(outside.max() <= args.max_overreach and missing.max() < 0.001),
            scope="Sampled boundary approximation only; no robot grasp or textile calibration.",
            recording=False,
        )
        (folder / "contact-boundary-diagnostic.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )
        print(json.dumps(result), flush=True)
        results.append(result)
    if not results or not all(row["passed"] for row in results):
        raise RuntimeError("The sampled pillow contact boundary did not meet its declared limits.")


if __name__ == "__main__":
    main()
