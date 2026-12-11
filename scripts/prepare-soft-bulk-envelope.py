"""Physical bulk envelope of a furry scan, with separately retained source visuals."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import binary_closing, binary_fill_holes, distance_transform_edt, gaussian_filter
from skimage.measure import marching_cubes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pitch", type=float, default=0.002)
    args = parser.parse_args()
    if not 0.001 <= args.pitch <= 0.004:
        raise ValueError("Choose an explicit fine physical envelope resolution.")
    args.output.mkdir(parents=True, exist_ok=False)
    source = trimesh.load_mesh(args.source, process=True)
    if not source.is_watertight or source.volume <= 0:
        raise ValueError("The source must be a closed principal scan surface.")
    voxel = source.voxelized(args.pitch)
    occupied = np.pad(voxel.matrix, 3)
    closed = binary_fill_holes(binary_closing(occupied, iterations=1))
    signed = distance_transform_edt(closed) - distance_transform_edt(~closed)
    smoothed = gaussian_filter(signed, sigma=0.6)
    vertices, faces, _, _ = marching_cubes(smoothed, level=0.35, spacing=(args.pitch,) * 3)
    vertices += voxel.transform[:3, 3] - 3 * args.pitch
    surface = trimesh.Trimesh(vertices, faces, process=True)
    surface.fix_normals()
    if not surface.is_watertight or surface.volume <= 0:
        raise ValueError("The bulk envelope must enclose a positive volume.")
    surface.export(args.output / "surface.obj")
    receipt = dict(
        source_sha256=hashlib.sha256(args.source.read_bytes()).hexdigest(),
        pitch_m=args.pitch,
        physical_surface_faces=len(surface.faces),
        physical_surface_vertices=len(surface.vertices),
        source_surface_euler_number=int(source.euler_number),
        physical_surface_euler_number=int(surface.euler_number),
        source_volume_m3=float(source.volume),
        physical_volume_m3=float(surface.volume),
        model="homogenized bulk envelope; microscopic scan tunnels closed",
        original_visual_geometry_modified=False,
        physical_calibration=False,
        native_material_qualified=False,
        recording=False,
        files={
            "surface.obj": hashlib.sha256((args.output / "surface.obj").read_bytes()).hexdigest()
        },
    )
    (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
