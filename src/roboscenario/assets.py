"""Pinned, on-demand YCB scans with explicit physical approximations and provenance."""

import fcntl
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from importlib.resources import files
from pathlib import Path

import numpy as np


def registry():
    return json.loads(files("roboscenario").joinpath("ycb-assets.json").read_text())


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cache_root():
    return (
        Path(os.environ.get("ROBOSCENARIO_ASSET_CACHE", Path.home() / ".cache/roboscenario/assets"))
        .expanduser()
        .resolve()
    )


def asset_provenance(key):
    item = registry()[key]
    return {
        k: item[k]
        for k in (
            "provider",
            "object_id",
            "source",
            "archive_url",
            "archive_sha256",
            "license",
            "credit",
        )
    } | {
        "processing": "Metric scan centred without scaling; original scan orientation; 1024px texture",
        "collision": "MuJoCo convex hull of the scan; no concave-handle/container claim",
        "inertia": "Assigned mass and bounding-box diagonal approximation; not measured object dynamics",
    }


def _valid(folder, key):
    try:
        value = json.loads((folder / "manifest.json").read_text())
        return (
            value["archive_sha256"] == registry()[key]["archive_sha256"]
            and value["processing_version"] == 1
            and set(value["files"]) == {"visual.obj", "texture.png", "model.xml"}
            and all(
                not (folder / name).is_symlink() and digest(folder / name) == expected
                for name, expected in value["files"].items()
            )
        )
    except (OSError, ValueError, KeyError):
        return False


def _member(archive, path, limit):
    item = archive.getmember(path)
    if not item.isfile() or item.size > limit:
        raise ValueError("Unsupported or oversized YCB archive member")
    stream = archive.extractfile(item)
    if stream is None:
        raise ValueError("Missing YCB archive data")
    return stream.read(limit + 1)


def _prepare(archive_path, folder, final_folder, key):
    import io

    from PIL import Image

    entry = registry()[key]
    if digest(archive_path) != entry["archive_sha256"]:
        raise ValueError(
            f"YCB archive checksum mismatch: {key}; existing cached assets are preserved"
        )
    with tarfile.open(archive_path) as archive:
        base = entry["object_id"] + "/google_16k/"
        mesh = _member(archive, base + "textured.obj", 8_000_000).decode("utf-8")
        texture = _member(archive, base + "texture_map.png", 24_000_000)
    lines = mesh.splitlines()
    points = np.array(
        [[float(x) for x in line.split()[1:4]] for line in lines if line.startswith("v ")]
    )
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("Invalid scan vertices")
    if not np.allclose(np.ptp(points, axis=0) / 2, entry["size"], atol=1e-8):
        raise ValueError("Scan bounds differ from pinned registry")
    centre = (points.max(axis=0) + points.min(axis=0)) / 2
    result = []
    for line in lines:
        if line.startswith("v "):
            vertex = np.array([float(x) for x in line.split()[1:4]]) - centre
            line = "v " + " ".join(f"{v:.9f}" for v in vertex)
        if not line.startswith(("mtllib ", "usemtl ")):
            result.append(line)
    (folder / "visual.obj").write_text("\n".join(result) + "\n")
    with Image.open(io.BytesIO(texture)) as image:
        image = image.convert("RGB")
        image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        image.save(folder / "texture.png")
    sx, sy, sz = entry["size"]
    root = ET.Element("mujoco", model=key)
    assets = ET.SubElement(root, "asset")
    ET.SubElement(assets, "mesh", name="scan", file=str(final_folder / "visual.obj"))
    ET.SubElement(
        assets, "texture", name="scan_texture", type="2d", file=str(final_folder / "texture.png")
    )
    ET.SubElement(
        assets,
        "material",
        name="scan_material",
        texture="scan_texture",
        specular=".15",
        shininess=".1",
    )
    outer = ET.SubElement(ET.SubElement(root, "worldbody"), "body")
    body = ET.SubElement(outer, "body", name="object")
    ET.SubElement(
        body,
        "geom",
        name="collision",
        type="mesh",
        mesh="scan",
        group="0",
        rgba="0 0 0 0",
        friction="1 .005 .0001",
    )
    ET.SubElement(
        body,
        "geom",
        name="visual",
        type="mesh",
        mesh="scan",
        group="1",
        material="scan_material",
        contype="0",
        conaffinity="0",
        density="0",
    )
    for name, xyz in [
        ("bottom_site", [0, 0, -sz]),
        ("top_site", [0, 0, sz]),
        ("horizontal_radius_site", [sx, sy, 0]),
    ]:
        ET.SubElement(
            outer, "site", name=name, pos=" ".join(str(v) for v in xyz), size=".001", rgba="0 0 0 0"
        )
    ET.ElementTree(root).write(folder / "model.xml", encoding="unicode")
    manifest = {
        **asset_provenance(key),
        "processing_version": 1,
        "files": {
            name: digest(folder / name) for name in ("visual.obj", "texture.png", "model.xml")
        },
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def ensure_asset(key, *, root=None):
    """Fetch only an allowlisted object, verify its pin and atomically cache derived assets."""
    entry = registry()[key]
    root = Path(root).expanduser().resolve() if root else cache_root()
    root.mkdir(parents=True, exist_ok=True)
    folder = root / key
    with (root / ".prepare.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if _valid(folder, key):
            return folder
        with tempfile.TemporaryDirectory(prefix=".prepare-", dir=root) as temporary:
            stage = Path(temporary)
            archive = stage / "source.tgz"
            print(
                f"[assets] Downloading {entry['name']} ({entry['archive_bytes'] / 1_000_000:.1f} MB); other scans are not downloaded",
                flush=True,
            )
            request = urllib.request.Request(
                entry["archive_url"], headers={"User-Agent": "RoboScenario/0.1 public-asset-loader"}
            )
            with (
                urllib.request.urlopen(request, timeout=45) as response,
                archive.open("wb") as target,
            ):
                total = 0
                while data := response.read(1024 * 1024):
                    total += len(data)
                    if total > 32_000_000 or total > entry["archive_bytes"]:
                        raise ValueError("YCB archive exceeds pinned size limit")
                    target.write(data)
            if total != entry["archive_bytes"]:
                raise ValueError("YCB archive size differs from pinned source")
            prepared = stage / "prepared"
            prepared.mkdir()
            _prepare(archive, prepared, folder, key)
            if folder.exists():
                shutil.move(folder, stage / "invalid-cache")
            prepared.rename(folder)
            print(
                f"[assets] {entry['name']} ready; verified CC BY 4.0 source and cache hashes",
                flush=True,
            )
    return folder


def make_object(key, name):
    from robosuite.models.objects import MujocoXMLObject

    folder = ensure_asset(key)
    obj = MujocoXMLObject(
        str(folder / "model.xml"),
        name=name,
        joints=[{"type": "free", "damping": ".0005"}],
        obj_type="all",
        duplicate_collision_geoms=False,
    )
    obj.size = np.array(registry()[key]["size"])
    return obj
