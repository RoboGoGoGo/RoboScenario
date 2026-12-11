"""Retain complete pillow visuals with repaired native mesh-SDF rigid contacts."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import trimesh


def exhaustive_signed_distance(mesh, points):
    # The accelerated proximity reference misses the nearest triangle at a few
    # narrow folds. Compare every triangle in bounded batches instead.
    distance = np.concatenate(
        [
            trimesh.proximity.closest_point_naive(mesh, batch)[1]
            for batch in np.array_split(points, max(1, int(np.ceil(len(points) / 64))))
        ]
    )
    return distance * np.where(mesh.contains(points), -1, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--visual", type=Path, default=Path("runs/asset-candidates/individual-room-pillows-v3")
    )
    parser.add_argument(
        "--physical", type=Path, default=Path("runs/asset-candidates/pillow-repaired-volume-v4")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/room-pillows-sdf-v1")
    )
    parser.add_argument("--contact", choices=("builtin", "exact"), default="builtin")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for slug in ("throw_pillow_01", "throw_pillow_02"):
        original, physical, target = args.visual / slug, args.physical / slug, args.output / slug
        target.mkdir()
        manifest = json.loads((original / "manifest.json").read_text())
        volume = json.loads((physical / "manifest.json").read_text())
        diagnostic = json.loads((physical / "volume-diagnostic.json").read_text())
        if diagnostic.get("passed") is not True:
            raise ValueError("Qualify the repaired physical boundary first.")
        for root, receipt in ((original, manifest), (physical, volume)):
            for name, expected in receipt["files"].items():
                if (
                    Path(name).name != name
                    or hashlib.sha256((root / name).read_bytes()).hexdigest() != expected
                ):
                    raise ValueError("Pillow source identity changed: " + name)
        if volume["source_visual_sha256"] != manifest["files"]["model.obj"]:
            raise ValueError("The repaired contact boundary belongs to another pillow.")
        for name in (
            "model.obj",
            "texture.png",
            "normal.png",
            "metallic-roughness.png",
            "ATTRIBUTION.txt",
        ):
            shutil.copy2(original / name, target / name)
        shutil.copy2(physical / "physical-boundary.obj", target / "physical-boundary.obj")
        mesh = trimesh.load_mesh(
            target / "physical-boundary.obj", process=False, skip_materials=True
        )
        mesh.density = 1 / mesh.volume
        inertia = mesh.moment_inertia
        if not np.isfinite(inertia).all() or np.linalg.eigvalsh(inertia).min() <= 0:
            raise ValueError("The repaired boundary must have positive native inertia.")
        visual = trimesh.load_mesh(target / "model.obj", process=False, skip_materials=True)
        outward = mesh.triangles_center + 0.003 * mesh.face_normals
        inward = mesh.triangles_center - 0.003 * mesh.face_normals
        probe_points = np.concatenate((outward, inward))
        expected_distance = exhaustive_signed_distance(mesh, probe_points)
        hull_depth = trimesh.proximity.signed_distance(mesh.convex_hull, outward)
        eligible = np.flatnonzero(
            (expected_distance[: len(outward)] > 0.0025) & (hull_depth > 0.005)
        )
        if len(eligible) == 0:
            raise ValueError("The native contact check needs a measured concavity probe.")
        probe = eligible[np.argmax(hull_depth[eligible])]
        np.savez_compressed(
            target / "contact-reference.npz",
            source_points=np.concatenate((visual.vertices, visual.triangles_center)),
            physical_points=np.concatenate((mesh.vertices, mesh.triangles_center)),
            probe_points=probe_points,
            expected_signed_distance_m=expected_distance,
            contact_center=mesh.triangles_center[probe] + 0.0005 * mesh.face_normals[probe],
            gap_center=outward[probe],
            gap_convex_hull_depth_m=hull_depth[probe],
        )
        receipt = dict(
            source=manifest["source"],
            asset=slug,
            source_url=manifest["source_url"],
            license=manifest["license"],
            license_url=manifest["license_url"],
            authors=manifest["authors"],
            source_manifest_sha256=hashlib.sha256(
                (original / "manifest.json").read_bytes()
            ).hexdigest(),
            physical_manifest_sha256=hashlib.sha256(
                (physical / "manifest.json").read_bytes()
            ).hexdigest(),
            parts=manifest["parts"],
            geometry_decimated=False,
            visual_triangles=int(manifest["parts"][0]["faces"]),
            collision_type="mujoco.sdf.sdflib"
            if args.contact == "builtin"
            else "roboscenario.sdf.mesh",
            collision_mesh="physical-boundary.obj",
            center_of_mass_m=mesh.center_mass.tolist(),
            inertia_per_kg_m2=inertia.tolist(),
            rigid_contact_only=True,
            physical_calibration=False,
            native_contact_qualified=False,
            signed_distance_reference="Exhaustive triangle distances in batches of at most 64; independent ray-parity sign",
            recording=False,
            files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()},
        )
        (target / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "asset": slug,
                    "visual_triangles": receipt["visual_triangles"],
                    "native_contact": "mesh SDF",
                    "recording": False,
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
