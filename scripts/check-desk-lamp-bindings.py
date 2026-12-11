"""Independently verify source rig inputs, without claiming physical articulation."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import trimesh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    folder = root / "runs/asset-candidates/desk-lamp-native-bindings-v1"
    original = root / "runs/asset-candidates/desk-lamp-rig"
    raw = (folder / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    results = []
    for part in manifest["parts"]:
        obj = original / part["mesh"]
        binding = folder / part["binding_file"]
        assert hashlib.sha256(obj.read_bytes()).hexdigest() == part["original_obj_sha256"]
        assert hashlib.sha256(binding.read_bytes()).hexdigest() == part["binding_sha256"]
        data = np.load(binding, allow_pickle=False)
        source = {key: [] for key in ("v", "vt", "vn", "f")}
        for line in obj.read_text().splitlines():
            words = line.split()
            if words and words[0] in source:
                source[words[0]].append(words[1:])
        vertices = np.asarray(source["v"], dtype=float)
        normals = np.asarray(source["vn"], dtype=float)
        uv = np.asarray(source["vt"], dtype=float)
        faces = np.asarray([[int(v.split("/")[0]) - 1 for v in f] for f in source["f"]])
        for name, expected in (("positions", vertices), ("normals", normals), ("texcoords", uv)):
            np.testing.assert_allclose(data[name], expected, atol=1e-9, rtol=0)
        np.testing.assert_array_equal(data["faces"], faces)
        weights = data["weights"]
        assert weights.shape == (len(vertices), len(part["groups"]))
        assert np.isfinite(weights).all() and np.all((weights >= 0) & (weights <= 1))
        assert np.all(weights.sum(1) <= 1 + 1e-6)
        results.append(
            dict(
                mesh=part["mesh"],
                faces=len(faces),
                matched_positions_normals_uv_faces=True,
                corner_weights_retained=True,
            )
        )
    wires = []
    for wire in manifest["wire_paths"]:
        data = np.load(folder / wire["file"], allow_pickle=False)
        positions, edges = data["positions"], data["edges"]
        degree = np.bincount(edges.ravel(), minlength=len(positions))
        assert np.sum(degree == 1) == 2 and np.all((degree == 1) | (degree == 2))
        assert len(edges) == len(positions) - 1
        assert np.isfinite(positions).all() and np.all(
            np.linalg.norm(np.diff(positions, axis=0), axis=1) > 0
        )
        part = next(
            p
            for p in manifest["parts"]
            if p["mesh"] == wire["name"].replace("cur_", "geo_") + ".obj"
        )
        visual = np.load(folder / part["binding_file"], allow_pickle=False)["positions"]
        # The evaluated authoring curve must run inside the detailed tube.
        triangles = np.load(folder / part["binding_file"], allow_pickle=False)["faces"]
        mesh = trimesh.Trimesh(visual, triangles, process=False)
        distances = trimesh.proximity.closest_point_naive(mesh, positions)[1]
        assert distances.max() < 0.003
        wires.append(
            dict(
                name=wire["name"],
                vertices=len(positions),
                edges=len(edges),
                maximum_nearest_tube_surface_distance_m=float(distances.max()),
            )
        )
    receipt = dict(
        passed=True,
        format="roboscenario-lamp-binding-integrity-v1",
        asset_manifest_sha256=hashlib.sha256(raw).hexdigest(),
        source_faces=sum(p["faces"] for p in results),
        results=results,
        wire_paths=wires,
        scope="source geometry, UVs, normals, topology, weights and evaluated authoring paths",
        native_mechanism_qualified=False,
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                passed=True,
                source_faces=receipt["source_faces"],
                parts=len(results),
                wire_paths=wires,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
