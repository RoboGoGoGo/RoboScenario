"""Prepare individual full-detail scanned toy candidates, not a data corpus.

Keep the pinned source files, original texture resolution and every visual
triangle. Translate the source meshes to a centred, floor-level object frame.
These rigid scan surrogates are not textile or articulated-toy qualification.
"""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

REVISION = "6ff8d275cebfd5b47e49685e3cfbe64b20e49a3c"
REPOSITORY = "https://github.com/kevinzakka/mujoco_scanned_objects"
RAW = "https://raw.githubusercontent.com/kevinzakka/mujoco_scanned_objects/" + REVISION
ASSETS = (
    "Lovable_Huggable_Cuddly_Boutique_Teddy_Bear_Beige",
    "BABY_CAR",
    "BUILD_A_ROBOT",
    "CAR_CARRIER_TRAIN",
)
AGENT = "RoboScenario-ScannedAssetPreparation/0.1"


def fetch(url, path, *, git_sha=None):
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(request, timeout=90) as response:
            content = response.read()
        if git_sha:
            actual = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
            if actual != git_sha:
                raise ValueError("Pinned source Git checksum mismatch: " + path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    content = path.read_bytes()
    if git_sha:
        actual = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
        if actual != git_sha:
            raise ValueError("Cached source Git checksum mismatch: " + path.name)
    return content


def translate_obj(source, destination, origin):
    # Preserve faces, UVs, normals and vertex order. Only the rigid frame moves.
    lines = []
    for line in source.read_text().splitlines(keepends=True):
        if line.startswith("v "):
            values = line.split()
            point = np.asarray(values[1:4], dtype=float) - origin
            line = "v " + " ".join(f"{v:.17g}" for v in point)
            line += (" " + " ".join(values[4:]) if len(values) > 4 else "") + "\n"
        lines.append(line)
    destination.write_text("".join(lines))


def prepare(slug, sources, output):
    source, target = sources / slug, output / slug
    if target.exists():
        raise ValueError("Use a new candidate output directory: " + str(target))
    listing = fetch(
        f"https://api.github.com/repos/kevinzakka/mujoco_scanned_objects/contents/models/{slug}?ref={REVISION}",
        source / "files.json",
    )
    files = json.loads(listing)
    selected = [
        row
        for row in files
        if row["name"].endswith(".obj") or row["name"] in ("texture.png", "model.xml")
    ]
    for row in selected:
        name = row["name"]
        if Path(name).name != name or row["type"] != "file":
            raise ValueError("Invalid source asset path")
        fetch(f"{RAW}/models/{slug}/{name}", source / name, git_sha=row["sha"])
    original = source / "original-v1"
    fuel = f"https://fuel.gazebosim.org/1.0/GoogleResearch/models/{slug}"
    metadata = json.loads(fetch(fuel, original / "metadata.json"))
    if metadata.get("owner") != "GoogleResearch" or "Attribution 4.0" not in metadata.get(
        "license_name", ""
    ):
        raise ValueError("The original scan must retain GoogleResearch CC-BY-4.0 provenance.")
    for name in ("materials/textures/texture.png", "meshes/model.obj", "model.sdf"):
        fetch(fuel + "/1/files/" + name, original / name)
    mesh = trimesh.load_mesh(original / "meshes/model.obj", process=False, skip_materials=True)
    converted = trimesh.load_mesh(source / "model.obj", process=False, skip_materials=True)
    if not np.allclose(mesh.bounds, converted.bounds, atol=1e-6):
        raise ValueError(
            "Original visuals and converted contact hulls use different object frames."
        )
    low, high = mesh.bounds
    origin = np.r_[(low[:2] + high[:2]) / 2, low[2]]
    target.mkdir(parents=True)
    collisions, volumes = [], []
    for row in selected:
        name = row["name"]
        if name.endswith(".obj"):
            input_mesh = original / "meshes/model.obj" if name == "model.obj" else source / name
            translate_obj(input_mesh, target / name, origin)
            if name.startswith("model_collision_"):
                hull = trimesh.load_mesh(target / name, process=False, skip_materials=True)
                collisions.append(name)
                volumes.append(float(abs(hull.convex_hull.volume)))
        elif name == "texture.png":
            (target / name).write_bytes((original / "materials/textures/texture.png").read_bytes())
    # Verify that translation retained the complete visual topology and UVs.
    prepared = trimesh.load_mesh(target / "model.obj", process=False, skip_materials=True)
    assert np.array_equal(prepared.faces, mesh.faces)
    assert np.allclose(prepared.vertices + origin, mesh.vertices, atol=1e-12)
    image = Image.open(target / "texture.png")
    attribution = (
        f"{slug}\nGoogle Scanned Objects by Google LLC.\n"
        "3D scan and texture: Creative Commons Attribution 4.0 International.\n"
        "https://creativecommons.org/licenses/by/4.0/\n"
        "https://research.google/pubs/google-scanned-objects-a-high-quality-dataset-of-3d-scanned-household-items/\n"
        f"Original scan version 1: {fuel}/1\n"
        f"MuJoCo contact conversion: {REPOSITORY}/tree/{REVISION}\n"
        "Original visual triangles and texture retained; rigid frame translated for floor-level placement.\n"
        "Contact hulls are approximate. No textile, mechanism or physical calibration is implied.\n"
    )
    (target / "ATTRIBUTION.txt").write_text(attribution)
    (target / "SOURCE_XML_LICENSE.txt").write_bytes(
        fetch(RAW + "/LICENSE", sources / ("MIT-LICENSE-" + REVISION + ".txt"))
    )
    manifest = dict(
        source="Google Scanned Objects",
        asset=slug,
        source_url=f"{REPOSITORY}/tree/{REVISION}/models/{slug}",
        source_revision=REVISION,
        original_source_url=fuel + "/1",
        license="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        authors={
            "Google LLC": "Original full-resolution scan and texture",
            "Kevin Zakka": "MuJoCo contact conversion",
        },
        geometry_decimated=False,
        native_mechanism_qualified=False,
        physical_scope="Rigid scanned surrogate; no soft material, wheel or other articulated mechanism.",
        bounds_m=(high - low).tolist(),
        origin_shift_m=origin.tolist(),
        parts=[
            dict(
                mesh="model.obj",
                texture="texture.png",
                vertices=len(mesh.vertices),
                faces=len(mesh.faces),
            )
        ],
        texture_size=list(image.size),
        collision_meshes=collisions,
        collision_volume_m3=volumes,
        collision_method="Source V-HACD approximation, 32 hulls",
        sources={
            row["name"]: hashlib.sha256((source / row["name"]).read_bytes()).hexdigest()
            for row in selected
        },
    )
    manifest["original_sources"] = {
        str(p.relative_to(original)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in original.rglob("*")
        if p.is_file()
    }
    manifest["files"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir() if p.is_file()
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        json.dumps(
            {
                "asset": slug,
                "faces": len(mesh.faces),
                "texture_size": list(image.size),
                "bounds_m": manifest["bounds_m"],
                "recording": False,
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", nargs="+", choices=ASSETS)
    parser.add_argument(
        "--sources", type=Path, default=Path("runs/asset-sources/google-scanned-objects")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/scanned-room-toys-source-v2")
    )
    args = parser.parse_args()
    for slug in args.assets:
        prepare(slug, args.sources, args.output)


if __name__ == "__main__":
    main()
