"""CPU projective TSDF fusion and tetrahedral surface extraction from RGB-D.

Only supplied mapping images, metric depths, poses and static masks are used.
Unknown voxels remain unknown; extraction requires all eight cube samples to
have observations. This is not RGB-only reconstruction or a learned model.
"""

import itertools

import numpy as np

from .room_observations import unproject
from .room_rgbd_capture import validate_frame

CORNER = np.array(
    [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
    dtype=np.int64,
)
TETRA = ((0, 5, 1, 6), (0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6))


def srgb_to_linear(rgb):
    values = np.asarray(rgb, dtype=np.float32) / 255
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(values):
    values = np.clip(values, 0, 1)
    rgb = np.where(values <= 0.0031308, values * 12.92, 1.055 * values ** (1 / 2.4) - 0.055)
    return np.rint(rgb * 255).astype(np.uint8)


class DenseTSDF:
    def __init__(self, origin, shape, *, voxel_size=0.03, truncation=None, max_voxels=24000000):
        origin, shape = np.asarray(origin, dtype=float), np.asarray(shape)
        if (
            origin.shape != (3,)
            or not np.isfinite(origin).all()
            or shape.shape != (3,)
            or (shape.dtype.kind not in "iu" or (shape < 2).any())
        ):
            raise ValueError("Declare a finite origin and three positive integer grid dimensions")
        if not np.isfinite(voxel_size) or not 0.005 <= voxel_size <= 0.2:
            raise ValueError("Use a 5–200 mm voxel size")
        truncation = float(truncation or 4 * voxel_size)
        if not np.isfinite(truncation) or truncation < 2 * voxel_size:
            raise ValueError("Use a TSDF truncation of at least two voxels")
        if np.prod(shape.astype(object)) > max_voxels:
            raise ValueError("Capture bounds exceed the declared voxel budget")
        self.origin, self.shape = origin, tuple(map(int, shape))
        self.voxel_size, self.truncation = float(voxel_size), truncation
        self.sdf = np.ones(self.shape, dtype=np.float32)
        self.weight = np.zeros(self.shape, dtype=np.uint16)
        self.color_sum = np.zeros((*self.shape, 3), dtype=np.float32)
        self.color_weight = np.zeros(self.shape, dtype=np.uint16)
        self.frames = []

    @classmethod
    def from_frames(cls, frames, *, voxel_size=0.03, max_voxels=24000000):
        if not frames or any(frame["split"] != "mapping" for frame in frames):
            raise ValueError("Fusion accepts mapping frames only")
        low, high = np.full(3, np.inf), np.full(3, -np.inf)
        for frame in frames:
            validate_frame(frame)
            points = unproject(frame["depth_m"], frame["calibration"])
            valid = frame["static_mask"] & np.isfinite(frame["depth_m"])
            if valid.any():
                low = np.minimum(low, points[valid].min(axis=0))
                high = np.maximum(high, points[valid].max(axis=0))
        if not np.isfinite(low).all():
            raise ValueError("No finite static mapping depth is available")
        origin = np.floor(low / voxel_size) * voxel_size - 2 * voxel_size
        shape = np.ceil((high + 2 * voxel_size - origin) / voxel_size).astype(int)
        return cls(origin, np.maximum(shape, 3), voxel_size=voxel_size, max_voxels=max_voxels)

    def integrate(self, frame, *, chunk_size=131072):
        validate_frame(frame)
        if frame["split"] != "mapping" or frame["id"] in self.frames:
            raise ValueError("Integrate each mapping frame once; query frames are held out")
        if len(self.frames) >= 60000:
            raise ValueError("The uint16 fusion weight budget is exhausted")
        calibration = frame["calibration"]
        transform = np.asarray(calibration["camera_to_world_cv"])
        k = np.asarray(calibration["K"])
        height, width = frame["depth_m"].shape
        color = srgb_to_linear(frame["rgb"])
        yz = self.shape[1] * self.shape[2]
        total = int(np.prod(self.shape))
        sdf, weights = self.sdf.ravel(), self.weight.ravel()
        colors, color_weights = self.color_sum.reshape(-1, 3), self.color_weight.ravel()
        for start in range(0, total, chunk_size):
            ids = np.arange(start, min(total, start + chunk_size), dtype=np.int64)
            grid = np.column_stack(
                (ids // yz, ids // self.shape[2] % self.shape[1], ids % self.shape[2])
            )
            world = self.origin + (grid + 0.5) * self.voxel_size
            camera = (world - transform[:3, 3]) @ transform[:3, :3]
            front = camera[:, 2] > calibration.get("near_clip_m", 0.005)
            ids, camera = ids[front], camera[front]
            if not len(ids):
                continue
            u = k[0, 0] * camera[:, 0] / camera[:, 2] + k[0, 2]
            v = k[1, 1] * camera[:, 1] / camera[:, 2] + k[1, 2]
            inside = (u >= 0) & (u < width) & (v >= 0) & (v < height)
            ids, camera = ids[inside], camera[inside]
            cols, rows = np.floor(u[inside]).astype(int), np.floor(v[inside]).astype(int)
            depth = frame["depth_m"][rows, cols]
            signed = depth - camera[:, 2]
            valid = (
                frame["static_mask"][rows, cols] & np.isfinite(depth) & (signed >= -self.truncation)
            )
            ids, signed, rows, cols = ids[valid], signed[valid], rows[valid], cols[valid]
            old = weights[ids].astype(np.float32)
            sdf[ids] = (sdf[ids] * old + np.minimum(signed / self.truncation, 1)) / (old + 1)
            weights[ids] += 1
            band = np.abs(signed) <= self.truncation
            band_ids = ids[band]
            colors[band_ids] += color[rows[band], cols[band]]
            color_weights[band_ids] += 1
        self.frames.append(frame["id"])

    def surface_mesh(self):
        """Extract a zero set without surfaces along unobserved volume boundaries."""
        corners = [
            tuple(slice(int(c), int(c) + size - 1) for c, size in zip(corner, self.shape))
            for corner in CORNER
        ]
        values = [self.sdf[key] for key in corners]
        observed = np.logical_and.reduce([self.weight[key] > 0 for key in corners])
        crossing = observed & (np.minimum.reduce(values) < 0) & (np.maximum.reduce(values) >= 0)
        cells = np.argwhere(crossing)
        if not len(cells):
            raise ValueError("Mapping views do not support an observed TSDF zero crossing")
        corner_ids = np.ravel_multi_index(
            (cells[:, None, :] + CORNER).transpose(2, 0, 1), self.shape
        )
        corner_values = self.sdf.ravel()[corner_ids]
        edges, orientations = [], []
        for tetra in TETRA:
            ids, val = corner_ids[:, tetra], corner_values[:, tetra]
            bits = ((val < 0) * (1 << np.arange(4))).sum(axis=1)
            for code in range(1, 15):
                selected = bits == code
                if not selected.any():
                    continue
                negative = [i for i in range(4) if code & (1 << i)]
                positive = [i for i in range(4) if i not in negative]
                if len(negative) == 1:
                    triangles = [[(negative[0], p) for p in positive]]
                elif len(positive) == 1:
                    triangles = [[(positive[0], n) for n in negative]]
                else:
                    a, b = negative
                    c, d = positive
                    triangles = [[(a, c), (b, c), (b, d)], [(a, c), (b, d), (a, d)]]
                direction = CORNER[np.asarray(tetra)[positive]].mean(0) - CORNER[
                    np.asarray(tetra)[negative]
                ].mean(0)
                for triangle in triangles:
                    pair = ids[selected][:, np.asarray(triangle)]
                    edges.append(np.sort(pair, axis=-1))
                    orientations.append(np.broadcast_to(direction, (len(pair), 3)))
        edge_pairs = np.concatenate(edges).reshape(-1, 2)
        unique, inverse = np.unique(edge_pairs, axis=0, return_inverse=True)
        endpoints = np.stack(np.unravel_index(unique.ravel(), self.shape), axis=-1).reshape(
            -1, 2, 3
        )
        signed = self.sdf.ravel()[unique]
        fraction = signed[:, 0] / (signed[:, 0] - signed[:, 1])
        coordinates = endpoints[:, 0] + fraction[:, None] * (endpoints[:, 1] - endpoints[:, 0])
        vertices = (self.origin + (coordinates + 0.5) * self.voxel_size).astype(np.float32)
        grid_color = self.color_sum.reshape(-1, 3) / np.maximum(
            self.color_weight.ravel()[:, None], 1
        )
        pair_color = grid_color[unique]
        colors = pair_color[:, 0] + fraction[:, None] * (pair_color[:, 1] - pair_color[:, 0])
        faces = inverse.reshape(-1, 3).astype(np.int32)
        normal = np.cross(
            vertices[faces[:, 1]] - vertices[faces[:, 0]],
            vertices[faces[:, 2]] - vertices[faces[:, 0]],
        )
        reverse = np.einsum("ij,ij->i", normal, np.concatenate(orientations)) < 0
        faces[reverse] = faces[reverse][:, [0, 2, 1]]
        nonzero = np.linalg.norm(normal, axis=1) > 1e-12
        return dict(
            vertices=vertices,
            faces=faces[nonzero],
            colors=linear_to_srgb(colors),
            voxel_size_m=self.voxel_size,
            truncation_m=self.truncation,
            mapping_frame_ids=list(self.frames),
            unknown_space_filled=False,
        )

    def collision_boxes(self):
        """Merge occupied surface-band voxels into exact-union axis-aligned boxes."""
        occupied = (
            (self.weight > 0)
            & (self.sdf < 0)
            & (self.sdf >= -1.5 * self.voxel_size / self.truncation)
        )
        runs = []
        for y, z in itertools.product(range(self.shape[1]), range(self.shape[2])):
            line = occupied[:, y, z]
            changes = np.flatnonzero(np.diff(np.r_[False, line, False].astype(np.int8)))
            runs.extend((int(a), int(b), y, y + 1, z, z + 1) for a, b in changes.reshape(-1, 2))
        # Merge X runs along Y, then merge the resulting XY rectangles along Z.
        for axis in (1, 2):
            first, last = 2 * axis, 2 * axis + 1
            others = [i for i in range(6) if i not in (first, last)]
            ordered = sorted(runs, key=lambda r: tuple(r[i] for i in others) + (r[first],))
            merged = []
            for row in ordered:
                if (
                    merged
                    and all(merged[-1][i] == row[i] for i in others)
                    and merged[-1][last] == row[first]
                ):
                    updated = list(merged[-1])
                    updated[last] = row[last]
                    merged[-1] = tuple(updated)
                else:
                    merged.append(row)
            runs = merged
        boxes = np.asarray(runs, dtype=np.int32).reshape(-1, 6)
        low, high = boxes[:, ::2], boxes[:, 1::2]
        return dict(
            centers_m=self.origin + (low + high) * (0.5 * self.voxel_size),
            half_sizes_m=(high - low) * (0.5 * self.voxel_size),
            grid_bounds=boxes,
            occupied_voxels=int(occupied.sum()),
            method="exact union of observed negative TSDF surface-band voxels",
        )
