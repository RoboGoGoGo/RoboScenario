"""Cluster the repaired pillow volume into bounded native convex contacts.

Every merge contains its input tetrahedra. Adaptive face sampling uses the
repaired surface's native signed distance and its Lipschitz bound, rather than
a volume-only concavity score. Original visual meshes and maps stay intact.
This preparation does not establish physical room interaction quality.
"""

import argparse
import hashlib
import heapq
import json
import runpy
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import mujoco
import numpy as np
from scipy.spatial import ConvexHull, QhullError


@dataclass
class Cluster:
    vertices: np.ndarray
    center: np.ndarray
    volume: float
    neighbors: set
    upper_bound: float = 0.0


class FaceBound:
    def __init__(self, query, model, data, geom, limit):
        self.query, self.model, self.data, self.geom = query, model, data, geom
        self.limit = limit - 1e-6
        self.samples = self.calls = 0

    def distances(self, points):
        points = np.ascontiguousarray(points, dtype=np.float64)
        result = np.zeros(len(points))
        if not self.query(
            self.model._address, self.data._address, self.geom, len(points), points, result
        ):
            raise ValueError("The native source distance query failed.")
        if not np.isfinite(result).all():
            raise ValueError("The native source distance query was not finite.")
        self.samples += len(points)
        self.calls += 1
        return result

    def check(self, triangles):
        pending = triangles
        upper_bound = -np.inf
        samples = 0
        for _ in range(12):
            centers = pending.mean(axis=1)
            distance = self.distances(centers)
            samples += len(centers)
            if distance.max() > self.limit:
                return None
            radius = np.linalg.norm(pending - centers[:, None, :], axis=2).max(axis=1)
            bounds = distance + radius
            accepted = bounds <= self.limit
            if accepted.any():
                upper_bound = max(upper_bound, float(bounds[accepted].max()))
            if accepted.all():
                return upper_bound
            if samples > 250000:
                return None
            tri = pending[~accepted]
            a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            pending = np.concatenate(
                (
                    np.stack((a, ab, ca), axis=1),
                    np.stack((ab, b, bc), axis=1),
                    np.stack((ca, bc, c), axis=1),
                    np.stack((ab, bc, ca), axis=1),
                )
            )
        return None


def cluster_volume(nodes, tetrahedra, field, max_vertices):
    tetra = nodes[tetrahedra]
    volumes = abs(np.linalg.det(np.transpose(tetra[:, :3] - tetra[:, 3, None], (0, 2, 1)))) / 6
    clusters = {
        i: Cluster(np.array(ids), tetra[i].mean(0), float(volumes[i]), set())
        for i, ids in enumerate(tetrahedra)
    }
    faces = {}
    for i, ids in enumerate(tetrahedra):
        for indices in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)):
            face = tuple(sorted(ids[list(indices)]))
            other = faces.pop(face, None)
            if other is None:
                faces[face] = i
            else:
                clusters[i].neighbors.add(other)
                clusters[other].neighbors.add(i)
    queue = []

    def push(a, b):
        ca, cb = clusters[a], clusters[b]
        cost = float(np.linalg.norm(ca.center - cb.center) / (ca.volume + cb.volume) ** (1 / 3))
        heapq.heappush(queue, (cost, min(a, b), max(a, b)))

    for i, cluster in clusters.items():
        for other in cluster.neighbors:
            if i < other:
                push(i, other)
    next_id = len(clusters)
    attempts = merges = 0
    started = time.monotonic()
    while queue:
        _, a, b = heapq.heappop(queue)
        if a not in clusters or b not in clusters:
            continue
        ca, cb = clusters[a], clusters[b]
        ids = np.union1d(ca.vertices, cb.vertices)
        attempts += 1
        try:
            hull = ConvexHull(nodes[ids])
        except QhullError:
            continue
        if len(hull.vertices) > max_vertices:
            continue
        bound = field.check(nodes[ids][hull.simplices])
        if bound is None:
            continue
        neighbors = (ca.neighbors | cb.neighbors) - {a, b}
        volume = ca.volume + cb.volume
        center = (ca.center * ca.volume + cb.center * cb.volume) / volume
        del clusters[a], clusters[b]
        clusters[next_id] = Cluster(ids[hull.vertices], center, volume, neighbors, bound)
        for neighbor in neighbors:
            clusters[neighbor].neighbors.difference_update((a, b))
            clusters[neighbor].neighbors.add(next_id)
            push(next_id, neighbor)
        next_id += 1
        merges += 1
        if merges % 500 == 0:
            print(
                json.dumps(
                    dict(
                        stage="merging",
                        clusters=len(clusters),
                        merges=merges,
                        attempts=attempts,
                        query_samples=field.samples,
                        wall_seconds=time.monotonic() - started,
                        recording=False,
                    )
                ),
                flush=True,
            )
    return clusters, dict(
        merges=merges,
        attempts=attempts,
        query_samples=field.samples,
        query_calls=field.calls,
        wall_seconds=time.monotonic() - started,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asset", choices=("throw_pillow_01", "throw_pillow_02"), default="throw_pillow_01"
    )
    parser.add_argument(
        "--source", type=Path, default=Path("runs/asset-candidates/room-pillows-sdf-v4")
    )
    parser.add_argument(
        "--physical", type=Path, default=Path("runs/asset-candidates/pillow-repaired-volume-v4")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/asset-candidates/room-pillows-convex-volume-v1")
    )
    parser.add_argument("--max-vertices", type=int, choices=(64, 128, 256), default=128)
    args = parser.parse_args()
    source, physical, target = (
        args.source / args.asset,
        args.physical / args.asset,
        args.output / args.asset,
    )
    target.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((source / "manifest.json").read_text())
    volume = json.loads((physical / "manifest.json").read_text())
    if (
        hashlib.sha256((physical / "manifest.json").read_bytes()).hexdigest()
        != manifest["physical_manifest_sha256"]
    ):
        raise ValueError("The source and repaired physical volume identities differ.")
    for folder, receipt in ((source, manifest), (physical, volume)):
        for name, expected in receipt["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("The source asset changed: " + name)
    reference = runpy.run_path(str(Path(__file__).with_name("check-pillow-sdf-contact.py")))
    model = reference["make_model"](args.source)
    data = mujoco.MjData(model)
    body_name = next(body for body, slug in reference["PILLOWS"] if slug == args.asset)
    body = model.body(body_name).id
    geom = next(
        i
        for i in range(model.ngeom)
        if model.geom_bodyid[i] == body and model.geom_type[i] == mujoco.mjtGeom.mjGEOM_SDF
    )
    field = FaceBound(reference["query_function"](), model, data, geom, 0.004)
    with np.load(physical / "physical-volume.npz", allow_pickle=False) as archive:
        nodes, elements = archive["nodes"], archive["elements"]
    clusters, statistics = cluster_volume(nodes, elements, field, args.max_vertices)
    collisions, volumes = [], []
    for index, cluster in enumerate(clusters.values()):
        points = nodes[cluster.vertices]
        hull = ConvexHull(points)
        # Qhull facet equations give the outward orientation for OBJ triangles.
        faces = hull.simplices.copy()
        normals = np.cross(
            points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]]
        )
        flip = np.einsum("ij,ij->i", normals, hull.equations[:, :3]) < 0
        faces[flip] = faces[flip][:, [0, 2, 1]]
        filename = f"contact-{index:04d}.obj"
        text = "".join("v " + " ".join(format(v, ".17g") for v in point) + "\n" for point in points)
        text += "".join("f " + " ".join(str(int(v) + 1) for v in face) + "\n" for face in faces)
        (target / filename).write_text(text)
        collisions.append(filename)
        volumes.append(float(hull.volume))
    for name in (
        "model.obj",
        "texture.png",
        "normal.png",
        "metallic-roughness.png",
        "ATTRIBUTION.txt",
    ):
        shutil.copy2(source / name, target / name)
    receipt = {
        k: v for k, v in manifest.items() if k not in ("files", "collision_mesh", "collision_type")
    }
    receipt.update(
        collision_type="convex-volume-clusters",
        collision_meshes=collisions,
        collision_volume_m3=volumes,
        source_manifest_sha256=hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest(),
        collision_method="Agglomerated repaired tetrahedra, native signed-distance face bound",
        repaired_surface_distance_limit_m=0.004,
        numeric_bound_margin_m=1e-6,
        maximum_face_upper_bound_m=max(c.upper_bound for c in clusters.values()),
        all_repaired_tetrahedra_retained=True,
        maximum_contact_vertices=args.max_vertices,
        statistics=statistics,
        native_contact_qualified=False,
        recording=False,
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()},
    )
    (target / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                stage="prepared",
                asset=args.asset,
                hulls=len(clusters),
                statistics=statistics,
                maximum_face_upper_bound_m=receipt["maximum_face_upper_bound_m"],
                recording=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
