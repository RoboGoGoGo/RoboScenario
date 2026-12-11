"""Separate the two complete CC0 throw pillows into independently movable assets.

Retain every source visual triangle and original 4K surface map. Only the rigid
object frame is translated. Separate CoACD contacts are rigid approximations;
this preparation does not qualify textile deformation or robot manipulation.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import coacd
import numpy as np
import trimesh


def translate_obj(source, target, origin):
    lines = []
    for line in source.read_text().splitlines(keepends=True):
        if line.startswith("v "):
            values = line.split()
            point = np.asarray(values[1:4], dtype=float) - origin
            line = "v " + " ".join(format(x, ".17g") for x in point)
            line += (" " + " ".join(values[4:]) if len(values) > 4 else "") + "\n"
        lines.append(line)
    target.write_text("".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("runs/asset-candidates/throw-pillows-source-v1/throw_pillows_01"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/individual-room-pillows-v1")
    )
    parser.add_argument("--hulls", type=int, choices=(-1, 16, 32, 64, 96, 128), default=16)
    parser.add_argument("--threshold", type=float, choices=(0.025, 0.01, 0.005), default=0.025)
    parser.add_argument("--exact-surface", action="store_true")
    parser.add_argument("--physical-root", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.source / "manifest.json").read_text())
    for name, expected in manifest["files"].items():
        if hashlib.sha256((args.source / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Original pillow source checksum changed: " + name)
    if args.output.exists():
        raise ValueError("Use a fresh pillow candidate directory.")
    args.output.mkdir(parents=True)
    for index, part in enumerate(manifest["parts"]):
        folder = args.output / f"throw_pillow_{index + 1:02d}"
        folder.mkdir()
        source = args.source / part["mesh"]
        original = trimesh.load_mesh(source, process=False, skip_materials=True)
        low, high = original.bounds
        origin = np.r_[(low[:2] + high[:2]) / 2, low[2]]
        translate_obj(source, folder / "model.obj", origin)
        visual = trimesh.load_mesh(folder / "model.obj", process=False, skip_materials=True)
        assert np.array_equal(visual.faces, original.faces)
        assert np.allclose(visual.vertices + origin, original.vertices, atol=1e-12)
        prepared = dict(part, mesh="model.obj")
        for role, filename in (
            ("texture", "texture.png"),
            ("normal_texture", "normal.png"),
            ("metallic_roughness_texture", "metallic-roughness.png"),
        ):
            shutil.copy2(args.source / part[role], folder / filename)
            prepared[role] = filename
        contact_source = visual.copy()
        physical_manifest_sha256 = None
        if args.physical_root is not None:
            physical = args.physical_root / folder.name
            receipt = json.loads((physical / "manifest.json").read_text())
            if (
                receipt["source_visual_sha256"]
                != hashlib.sha256((folder / "model.obj").read_bytes()).hexdigest()
            ):
                raise ValueError("Repaired contact volume belongs to another visual asset.")
            for name, expected in receipt["files"].items():
                if (
                    Path(name).name != name
                    or hashlib.sha256((physical / name).read_bytes()).hexdigest() != expected
                ):
                    raise ValueError("Repaired contact volume bytes changed: " + name)
            contact_source = trimesh.load_mesh(
                physical / "physical-boundary.obj", process=False, skip_materials=True
            )
            physical_manifest_sha256 = hashlib.sha256(
                (physical / "manifest.json").read_bytes()
            ).hexdigest()
        elif args.exact_surface:
            # UV/normal seams belong to the source visual. Weld only the
            # collision input so a closed pillow does not need voxel repair.
            contact_source.merge_vertices(merge_tex=True, merge_norm=True)
            if not contact_source.is_watertight or not contact_source.is_winding_consistent:
                raise ValueError(
                    "The direct contact source must enclose a consistently wound volume."
                )
        if not contact_source.is_watertight and args.physical_root is not None:
            raise ValueError("The repaired physical contact boundary must be closed.")
        hulls = coacd.run_coacd(
            coacd.Mesh(contact_source.vertices, contact_source.faces),
            threshold=args.threshold,
            max_convex_hull=args.hulls,
            preprocess_resolution=64,
            resolution=1500,
            mcts_nodes=12,
            mcts_iterations=40,
            seed=37,
            preprocess_mode="off" if args.exact_surface or args.physical_root else "auto",
        )
        collisions, volumes = [], []
        for number, (vertices, faces) in enumerate(hulls):
            hull = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
            name = f"contact-{number:02d}.obj"
            hull.export(folder / name)
            collisions.append(name)
            volumes.append(float(abs(hull.volume)))
        attribution = (
            "Throw Pillows 01 — individual full source pillow.\n"
            "Serhii Khromov / Poly Haven. CC0 1.0.\n"
            "https://polyhaven.com/a/throw_pillows_01\nhttps://polyhaven.com/license\n"
            "All source visual triangles and original 4K maps retained; rigid frame translated.\n"
            "Separate approximate rigid contacts are not textile or robot-grasp qualification.\n"
        )
        (folder / "ATTRIBUTION.txt").write_text(attribution)
        receipt = dict(
            source=manifest["source"],
            asset=f"throw_pillow_{index + 1:02d}",
            source_url=manifest["source_url"],
            original_source_url=manifest["source_url"],
            license=manifest["license"],
            license_url=manifest["license_url"],
            authors=manifest["authors"],
            source_part=part["source_node"],
            source_manifest_sha256=hashlib.sha256(
                (args.source / "manifest.json").read_bytes()
            ).hexdigest(),
            geometry_decimated=False,
            bounds_m=(high - low).tolist(),
            origin_shift_m=origin.tolist(),
            parts=[prepared],
            collision_meshes=collisions,
            collision_volume_m3=volumes,
            collision_method="CoACD approximate rigid hulls",
            collision_threshold=args.threshold,
            collision_hull_limit=args.hulls,
            contact_uv_seams_welded=args.exact_surface,
            contact_voxel_preprocessing=not (args.exact_surface or args.physical_root),
            contact_physical_root=str(args.physical_root) if args.physical_root else None,
            contact_physical_manifest_sha256=physical_manifest_sha256,
            native_mechanism_qualified=False,
            physical_calibration=False,
            recording=False,
            files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()},
        )
        (folder / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(
            json.dumps(
                dict(
                    asset=receipt["asset"],
                    visual_triangles=len(visual.faces),
                    contact_hulls=len(hulls),
                    recording=False,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
