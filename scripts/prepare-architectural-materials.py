#!/usr/bin/env python3
"""Retain original CC0 architectural maps and their real-world repeat dimensions."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image


def fetch(url, path, expected=None):
    if not path.exists():
        with urlopen(Request(url, headers={"User-Agent": "RoboScenario-AssetPreparation/0.1"}), timeout=120) as response:
            payload = response.read()
        if expected and hashlib.md5(payload).hexdigest() != expected["md5"]:
            raise ValueError("Original architectural map checksum mismatch")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(payload)
    payload = path.read_bytes()
    if expected and (len(payload) != expected["size"] or hashlib.md5(payload).hexdigest() != expected["md5"]):
        raise ValueError("Cached architectural map differs from source")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", choices=("interior_tiles", "painted_plaster_wall", "laminate_floor_02"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    folder = args.output / args.asset
    folder.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for kind in ("info", "files"):
        payload = fetch(f"https://api.polyhaven.com/{kind}/{args.asset}", folder / (kind + ".json"))
        metadata[kind] = json.loads(payload)
    maps = {}
    for role, key in (("color", "Diffuse"), ("normal", "nor_gl"), ("occlusion_roughness_metallic", "arm")):
        record = metadata["files"][key]["4k"]["png"]
        path = folder / (role + ".png")
        payload = fetch(record["url"], path, record)
        with Image.open(path) as image:
            dimensions = list(image.size)
        if dimensions != [4096, 4096]:
            raise ValueError("Use the original full 4K maps")
        maps[role] = dict(file=path.name, dimensions=dimensions, sha256=hashlib.sha256(payload).hexdigest(), **record)
    receipt = dict(
        schema="roboscenario-architectural-material-v1",
        asset=args.asset, source_url=f"https://polyhaven.com/a/{args.asset}",
        license="CC0-1.0", license_url="https://polyhaven.com/license",
        authors=metadata["info"]["authors"],
        repeat_dimensions_m=[value / 1000 for value in metadata["info"]["dimensions"]],
        maps=maps, original_map_bytes_preserved=True, maps_resampled=False,
        normal_convention="OpenGL", color_space="sRGB", data_map_color_space="linear",
        physical_material_calibrated=False, current_room_promoted=False,
        recording=False, generated_episodes=0,
    )
    target = folder / "manifest.json"
    text = json.dumps(receipt, indent=2) + "\n"
    if target.exists() and target.read_text() != text:
        raise ValueError("Keep existing material receipts; choose a new output for changed sources")
    target.write_text(text)
    print(json.dumps(dict(asset=args.asset, passed=True, full_resolution=True, current_room_promoted=False)))


if __name__ == "__main__":
    main()
