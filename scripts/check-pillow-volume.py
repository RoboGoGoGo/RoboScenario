"""Check repaired pillow volumes against their unchanged original visual surfaces."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--source", type=Path, default=Path("runs/asset-candidates/individual-room-pillows-v3")
    )
    args = parser.parse_args()
    for folder in sorted(args.root.iterdir()):
        receipt = json.loads((folder / "manifest.json").read_text())
        for name, expected in receipt["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("Physical volume identity changed: " + name)
        original = args.source / folder.name / "model.obj"
        if hashlib.sha256(original.read_bytes()).hexdigest() != receipt["source_visual_sha256"]:
            raise ValueError("The physical volume belongs to another source visual.")
        source = trimesh.load_mesh(original, process=False, skip_materials=True)
        boundary = trimesh.load_mesh(
            folder / "physical-boundary.obj", process=False, skip_materials=True
        )
        source_points = np.concatenate((source.vertices, source.triangles_center))
        physical_points = np.concatenate((boundary.vertices, boundary.triangles_center))
        _, to_source, _ = trimesh.proximity.closest_point(source, physical_points)
        _, to_physics, _ = trimesh.proximity.closest_point(boundary, source_points)
        with np.load(folder / "physical-volume.npz", allow_pickle=False) as physical:
            tetra = physical["nodes"][physical["elements"]]
        volume = abs(np.linalg.det(np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1)))) / 6
        result = dict(
            asset=folder.name,
            closed_boundary=bool(boundary.is_watertight),
            consistently_wound=bool(boundary.is_winding_consistent),
            maximum_sampled_physical_to_source_m=float(to_source.max()),
            maximum_sampled_source_to_physical_m=float(to_physics.max()),
            sampled_distance_limit_m=0.002,
            minimum_tetrahedron_volume_m3=float(volume.min()),
            volume_m3=float(volume.sum()),
            boundary_volume_error_m3=float(abs(boundary.volume - volume.sum())),
            source_visual_modified=False,
            scope="Physical volume topology and sampled surface approximation; no native contact qualification.",
            recording=False,
        )
        result["passed"] = bool(
            result["closed_boundary"]
            and result["consistently_wound"]
            and np.isfinite(volume).all()
            and volume.min() > 1e-16
            and max(to_source.max(), to_physics.max()) <= 0.002
            and result["boundary_volume_error_m3"] < 1e-8
        )
        (folder / "volume-diagnostic.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result), flush=True)
        if not result["passed"]:
            raise RuntimeError("The repaired pillow volume failed its declared geometry checks.")


if __name__ == "__main__":
    main()
