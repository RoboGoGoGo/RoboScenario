"""Retain original 4K CC0 textile maps with source hashes and attribution."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path


def fetch(url, path, md5=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        request = urllib.request.Request(
            url, headers={"User-Agent": "RoboScenario-AssetPreparation/0.1"}
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            data = response.read()
        if md5 and hashlib.md5(data).hexdigest() != md5:
            raise ValueError("Source texture checksum mismatch: " + str(path))
        path.write_bytes(data)
    if md5 and hashlib.md5(path.read_bytes()).hexdigest() != md5:
        raise ValueError("Cached source texture checksum mismatch: " + str(path))
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", choices=("terry_cloth", "cotton_jersey"), default="terry_cloth")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sources = root / "runs/asset-sources/polyhaven" / args.asset
    target = root / "src/roboscenario/assets/material_detail" / args.asset
    target.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for kind in ("info", "files"):
        path = fetch(f"https://api.polyhaven.com/{kind}/{args.asset}", sources / f"{kind}.json")
        metadata[kind] = json.loads(path.read_text())
    maps, records = {}, {}
    for role, key in (("color", "Diffuse"), ("normal", "nor_gl"), ("roughness", "Rough")):
        record = metadata["files"][key]["4k"]["png"]
        path = fetch(record["url"], target / f"{role}.png", record["md5"])
        maps[role] = path.name
        records[path.name] = dict(
            url=record["url"],
            md5=record["md5"],
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    receipt = dict(
        asset=args.asset,
        source="Poly Haven",
        source_url=f"https://polyhaven.com/a/{args.asset}",
        license="CC0-1.0",
        license_url="https://polyhaven.com/license",
        authors=metadata["info"]["authors"],
        dimensions_mm=metadata["info"]["dimensions"],
        resolution="4k",
        maps=maps,
        source_maps=records,
        maps_resampled=False,
        physical_material_calibrated=False,
    )
    (target / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(dict(asset=args.asset, authors=receipt["authors"], recording=False)))


if __name__ == "__main__":
    main()
