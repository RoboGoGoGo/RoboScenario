"""Check solid coverage and contact-boundary overreach against the original scan."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh

from roboscenario.surface_distance_bound import triangle_surface_bound


def solid_distance(mesh, points):
    distance = trimesh.proximity.closest_point(mesh, points)[1]
    return np.where(mesh.contains(points), 0.0, distance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--physical", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tolerance", type=float, default=0.003)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = trimesh.load_mesh(args.source, process=True)
    physical = trimesh.load_mesh(args.physical, process=True)
    if not source.is_watertight or not physical.is_watertight:
        raise ValueError("Both physical solids must be closed.")
    results = {}
    for label, triangles, target in [
        ("source_surface_coverage", source.triangles, physical),
        ("physical_contact_boundary_overreach", physical.triangles, source),
    ]:
        value = triangle_surface_bound(
            triangles, lambda p: solid_distance(target, p), tolerance=args.tolerance
        )
        results[label] = value
        print(json.dumps(dict(stage=label, **value)), flush=True)
    rng = np.random.default_rng(37)
    points = rng.uniform(physical.bounds[0], physical.bounds[1], size=(60000, 3))
    inside = []
    for first in range(0, len(points), 1024):
        block = points[first : first + 1024]
        inside.append(block[physical.contains(block)])
    points = np.concatenate(inside)
    maximum = 0.0
    for first in range(0, len(points), 512):
        maximum = max(
            maximum, float(solid_distance(source, points[first : first + 512]).max(initial=0))
        )
    passed = bool(all(v["passed"] for v in results.values()) and maximum <= args.tolerance)
    receipt = dict(
        passed=passed,
        tolerance_m=args.tolerance,
        results=results,
        sampled_interior_points=len(points),
        maximum_sampled_interior_overreach_m=maximum,
        interior_volume_bound_certified=False,
        source_sha256=hashlib.sha256(args.source.read_bytes()).hexdigest(),
        physical_sha256=hashlib.sha256(args.physical.read_bytes()).hexdigest(),
        source_visual_geometry_modified=False,
        native_material_qualified=False,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)
    if not passed:
        raise ValueError("The physical contact surface failed its explicit geometry bound.")


if __name__ == "__main__":
    main()
