"""Prepare stable hull equations for the existing source furniture contact layer."""

import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import ConvexHull

from roboscenario.room_detail import FURNITURE, ROOT


def main():
    target = Path("runs/asset-candidates/pillow-furniture-halfspaces-v1")
    target.mkdir(parents=True, exist_ok=False)
    assets = {}
    for _, slug, scale, _ in FURNITURE:
        folder = ROOT / slug
        raw = (folder / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        for name, expected in manifest["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("The original furniture identity changed: " + name)
        contacts = {}
        for name in manifest["collision_meshes"]:
            source = folder / name
            mesh = trimesh.load_mesh(source, process=False, skip_materials=True)
            vertices = np.asarray(mesh.vertices) * scale
            planes = ConvexHull(vertices).equations
            # Keep original double coefficients; use rounding only to find
            # repeated coplanar triangle faces.
            _, indices = np.unique(np.round(planes, 9), axis=0, return_index=True)
            planes = planes[np.sort(indices)]
            assert (vertices @ planes[:, :3].T + planes[:, 3]).max() < 1e-8
            contacts[name] = dict(
                source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                scale_m=[scale] * 3,
                planes_scaled=planes.tolist(),
            )
        assets[slug] = dict(
            source_manifest_sha256=hashlib.sha256(raw).hexdigest(), contacts=contacts
        )
    receipt = dict(
        assets=assets,
        source_visuals_changed=False,
        scope="The same convex hull contact surfaces, represented as scaled halfspaces for pillow-only contacts. Not Euclidean corner distances or room interaction qualification.",
        recording=False,
    )
    (target / "halfspaces.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(
            {
                "assets": len(assets),
                "convex_contacts": sum(len(a["contacts"]) for a in assets.values()),
                "recording": False,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
