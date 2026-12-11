"""Fetch attributed CC0 furniture and retain its full meshes and texture maps.

Run with the existing Genesis environment (trimesh, NumPy, Pillow). Sources and
their original checksums are retained alongside the portable MJCF mesh exports.
"""

import argparse
import hashlib
import json
import shutil
import urllib.request
from pathlib import Path, PurePosixPath

import coacd
import numpy as np
import trimesh

ASSETS = ("Sofa_01", "ArmChair_01", "modern_coffee_table_01")
AGENT = "RoboScenario-AssetPreparation/0.1"


def fetch(url, path, md5=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(request, timeout=90) as response:
            data = response.read()
        if md5 and hashlib.md5(data).hexdigest() != md5:
            raise ValueError("Source checksum mismatch: " + str(path))
        path.write_bytes(data)
    if md5 and hashlib.md5(path.read_bytes()).hexdigest() != md5:
        raise ValueError("Cached source checksum mismatch: " + str(path))
    return path


def prepare(slug, sources, output, *, max_contact_hulls=32, visual_only=False):
    folder = sources / slug
    catalog_path = fetch("https://api.polyhaven.com/info/" + slug, folder / "info.json")
    files_path = fetch("https://api.polyhaven.com/files/" + slug, folder / "files.json")
    catalog, files = json.loads(catalog_path.read_text()), json.loads(files_path.read_text())
    record = files["gltf"]["4k"]["gltf"]
    gltf = fetch(record["url"], folder / (slug + ".gltf"), record["md5"])
    source_files = [gltf]
    for name, value in record.get("include", {}).items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid source dependency path")
        source_files.append(fetch(value["url"], folder / relative, value["md5"]))
    scene = trimesh.load_scene(gltf, process=False)
    # glTF is Y-up; room MJCF is Z-up. Keep the authored face/vertex detail.
    rotation = trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])
    scene.apply_transform(rotation)
    meshes = []
    for node in scene.graph.nodes_geometry:
        transform, geometry = scene.graph[node]
        mesh = scene.geometry[geometry].copy()
        mesh.apply_transform(transform)
        mesh.metadata["source_node"] = str(node)
        mesh.metadata["source_node_origin_m"] = transform[:3, 3].tolist()
        meshes.append(mesh)
    bounds = np.array([mesh.bounds for mesh in meshes])
    low, high = bounds[:, 0].min(0), bounds[:, 1].max(0)
    origin = np.r_[(low[:2] + high[:2]) / 2, low[2]]
    target = output / slug
    target.mkdir(parents=True, exist_ok=True)
    parts, image_cache = [], {}

    def save_map(image, index, role):
        if image is None:
            return None
        if role == "color":
            image = image.convert("RGB")
        key = (image.mode, image.size, hashlib.sha256(image.tobytes()).hexdigest())
        if key not in image_cache:
            name = f"part-{index:02d}-{role}.png"
            image.save(target / name)
            image_cache[key] = name
        return image_cache[key]

    for index, mesh in enumerate(meshes):
        mesh.apply_translation(-origin)
        name = f"part-{index:02d}.obj"
        # OBJ retains visual UVs and normals; images are referenced explicitly in MJCF.
        mesh.export(target / name, include_normals=True, include_texture=True, write_texture=False)
        material = mesh.visual.material
        color = getattr(material, "baseColorTexture", None)
        if color is None:
            color = getattr(material, "image", None)
        texture = save_map(color, index, "color")
        normal = getattr(material, "normalTexture", None)
        roughness = getattr(material, "metallicRoughnessTexture", None)
        parts.append(
            dict(
                mesh=name,
                texture=texture,
                normal_texture=save_map(normal, index, "normal"),
                metallic_roughness_texture=save_map(roughness, index, "metallic-roughness"),
                source_material=getattr(material, "name", None),
                source_alpha_mode=getattr(material, "alphaMode", None),
                source_node=mesh.metadata["source_node"],
                source_node_origin_m=(
                    np.asarray(mesh.metadata["source_node_origin_m"]) - origin
                ).tolist(),
                vertices=len(mesh.vertices),
                faces=len(mesh.faces),
            )
        )
    combined = trimesh.util.concatenate(meshes)
    # Convex decomposition is only for contact geometry. The visual mesh is untouched.
    collision_parts = (
        []
        if visual_only
        else coacd.run_coacd(
            coacd.Mesh(combined.vertices, combined.faces),
            threshold=0.025,
            max_convex_hull=max_contact_hulls,
            preprocess_resolution=64,
            resolution=1500,
            mcts_nodes=12,
            mcts_iterations=40,
            seed=37,
        )
    )
    collisions, collision_volumes = [], []
    for index, (vertices, faces) in enumerate(collision_parts):
        name = f"contact-{index:02d}.obj"
        hull = trimesh.Trimesh(vertices, faces, process=False)
        hull.export(target / name)
        collisions.append(name)
        collision_volumes.append(float(abs(hull.volume)))
    provenance = dict(
        source="Poly Haven",
        asset=slug,
        source_url="https://polyhaven.com/a/" + slug,
        license="CC0-1.0",
        license_url="https://polyhaven.com/license",
        authors=catalog.get("authors", {}),
        bounds_m=(high - low).tolist(),
        origin_shift_m=origin.tolist(),
        parts=parts,
        geometry_decimated=False,
        collision_meshes=collisions,
        collision_volume_m3=collision_volumes,
        collision_method="not prepared" if visual_only else "CoACD",
        collision_threshold=0.025,
        collision_hull_limit=max_contact_hulls,
        sources={
            str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in source_files
        },
    )
    shutil.copy2(gltf, target / "source-layout.json")
    provenance["files"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in target.iterdir()
        if p.is_file() and p.name != "manifest.json"
    }
    (target / "manifest.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(
        json.dumps(
            {
                "asset": slug,
                "parts": len(parts),
                "faces": sum(p["faces"] for p in parts),
                "bounds_m": provenance["bounds_m"],
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument("--sources", type=Path, default=root / "runs/asset-sources/polyhaven")
    parser.add_argument("--output", type=Path, default=root / "src/roboscenario/assets/room_detail")
    parser.add_argument("--asset", action="append", help="Prepare only these Poly Haven asset IDs.")
    parser.add_argument("--max-contact-hulls", type=int, default=32)
    parser.add_argument(
        "--visual-only", action="store_true", help="Use a separately authored contact profile."
    )
    args = parser.parse_args()
    for slug in args.asset or ASSETS:
        if not 1 <= args.max_contact_hulls <= 256:
            raise ValueError("Choose between 1 and 256 contact hulls.")
        prepare(
            slug,
            args.sources,
            args.output,
            max_contact_hulls=args.max_contact_hulls,
            visual_only=args.visual_only,
        )


if __name__ == "__main__":
    main()
