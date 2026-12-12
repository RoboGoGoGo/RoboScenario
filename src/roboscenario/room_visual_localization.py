"""Image-only queries against a calibrated RGB-D SIFT landmark map.

Mapping uses supplied metric poses/depth. Query inference accepts RGB and
intrinsics only, with RANSAC rejection and no ground-truth pose assistance.
"""

import json
from pathlib import Path

import numpy as np

from .room_rgbd_capture import sha256


def image_features(rgb, *, maximum=4000, affine=False):
    import cv2

    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("Use uint8 RGB images for localization")
    cv2.setNumThreads(1)
    detector = cv2.SIFT_create(nfeatures=maximum, contrastThreshold=0.02)
    if affine:
        detector = cv2.AffineFeature_create(detector, maxTilt=2)
    keypoints, descriptors = detector.detectAndCompute(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), None)
    if descriptors is None:
        return np.empty((0, 2), np.float32), np.empty((0, 128), np.float32)
    return np.array([key.pt for key in keypoints], dtype=np.float32), descriptors


def mapping_landmarks(frame):
    if frame["split"] != "mapping":
        raise ValueError("Visual maps accept mapping frames only")
    pixels, descriptors = image_features(frame["rgb"], affine=True)
    height, width = frame["depth_m"].shape
    x, y = np.floor(pixels[:, 0]).astype(int), np.floor(pixels[:, 1]).astype(int)
    valid = (x >= 0) & (y >= 0) & (x + 1 < width) & (y + 1 < height)
    pixels, descriptors, x, y = pixels[valid], descriptors[valid], x[valid], y[valid]
    depths = np.stack(
        [frame["depth_m"][y + dy, x + dx] for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1))], axis=1
    )
    masks = np.stack(
        [frame["static_mask"][y + dy, x + dx] for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1))],
        axis=1,
    )
    valid = masks.all(axis=1) & np.isfinite(depths).all(axis=1)
    spread = np.ptp(np.nan_to_num(depths), axis=1)
    smooth = spread < np.maximum(0.03, 0.01 * np.nan_to_num(depths[:, 0]))
    smooth = smooth[valid]
    pixels, descriptors, depths, x, y = (
        pixels[valid],
        descriptors[valid],
        depths[valid],
        x[valid],
        y[valid],
    )
    dx, dy = pixels[:, 0] - x, pixels[:, 1] - y
    depth = (
        depths[:, 0] * (1 - dx) * (1 - dy)
        + depths[:, 1] * dx * (1 - dy)
        + depths[:, 2] * (1 - dx) * dy
        + depths[:, 3] * dx * dy
    )
    # Do not blend foreground and background depth at a furniture corner.
    # Keep the nearest sampled surface instead; cross-view RANSAC can reject
    # corners whose visible surface genuinely changes with viewpoint.
    nearest_x = np.clip(np.rint(pixels[:, 0]).astype(int), 0, width - 1)
    nearest_y = np.clip(np.rint(pixels[:, 1]).astype(int), 0, height - 1)
    depth = np.where(smooth, depth, frame["depth_m"][nearest_y, nearest_x])
    k = np.asarray(frame["calibration"]["K"])
    camera = (
        np.column_stack(
            (
                (pixels[:, 0] + 0.5 - k[0, 2]) / k[0, 0],
                (pixels[:, 1] + 0.5 - k[1, 2]) / k[1, 1],
                np.ones(len(pixels)),
            )
        )
        * depth[:, None]
    )
    pose = np.asarray(frame["calibration"]["camera_to_world_cv"])
    points = camera @ pose[:3, :3].T + pose[:3, 3]
    from .room_observations import unproject

    y_grid, x_grid = np.mgrid[:height:2, :width:2]
    photo_mask = frame["static_mask"][y_grid, x_grid] & np.isfinite(
        frame["depth_m"][y_grid, x_grid]
    )
    photo_pixels = np.column_stack((x_grid[photo_mask], y_grid[photo_mask])).astype(np.float32)
    photo_points = unproject(frame["depth_m"], frame["calibration"])[
        y_grid[photo_mask], x_grid[photo_mask]
    ]
    return dict(
        id=frame["id"],
        pixels=pixels,
        descriptors=descriptors,
        points_world_m=points.astype(np.float32),
        camera_origin_world_m=pose[:3, 3].tolist(),
        photo_points_world_m=photo_points.astype(np.float32),
        photo_pixels=photo_pixels,
        photo_rgb=frame["rgb"].copy(),
    )


class VisualLandmarkMap:
    def __init__(self, landmarks):
        self.landmarks = [row for row in landmarks if len(row["descriptors"]) >= 4]
        if not self.landmarks:
            raise ValueError("Mapping images contain insufficient static SIFT landmarks")
        points = np.concatenate(
            [
                *[row["points_world_m"] for row in self.landmarks],
                np.asarray([row["camera_origin_world_m"] for row in self.landmarks]),
            ]
        )
        self.low, self.high = points.min(0) - 1.0, points.max(0) + 1.0

    @classmethod
    def from_frames(cls, frames):
        return cls([mapping_landmarks(frame) for frame in frames])

    def save(self, folder):
        import cv2

        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=False)
        arrays = {}
        for i, row in enumerate(self.landmarks):
            arrays[f"descriptors_{i}"] = row["descriptors"]
            arrays[f"points_{i}"] = row["points_world_m"]
            for key in ("photo_points_world_m", "photo_pixels", "photo_rgb"):
                if key in row:
                    arrays[f"{key}_{i}"] = row[key]
        np.savez_compressed(folder / "landmarks.npz", **arrays)
        value = dict(
            schema="roboscenario-sift-landmark-map-v1",
            opencv_version=cv2.__version__,
            mapping_frame_ids=[row["id"] for row in self.landmarks],
            camera_origins_world_m=[row["camera_origin_world_m"] for row in self.landmarks],
            landmarks_per_frame=[len(row["descriptors"]) for row in self.landmarks],
            descriptor="SIFT with affine-sampled mapping views (maxTilt=2)",
            refinement="bounded direct RGB alignment against mapped reference points",
            query_inputs=["RGB", "pinhole intrinsics"],
            mapping_depth_and_poses_required=True,
            query_depth_required=False,
            query_pose_required=False,
            learned_foundation_model=False,
            landmarks_sha256=sha256(folder / "landmarks.npz"),
        )
        (folder / "map.json").write_text(json.dumps(value, indent=2) + "\n")
        return value

    @classmethod
    def load(cls, folder):
        folder = Path(folder)
        metadata = json.loads((folder / "map.json").read_text())
        if metadata.get("schema") != "roboscenario-sift-landmark-map-v1":
            raise ValueError("Unsupported visual landmark map")
        if (
            metadata.get("landmarks_sha256")
            and sha256(folder / "landmarks.npz") != metadata["landmarks_sha256"]
        ):
            raise ValueError("Visual landmark map checksum changed")
        with np.load(folder / "landmarks.npz", allow_pickle=False) as arrays:
            rows = [
                dict(
                    id=name,
                    descriptors=arrays[f"descriptors_{i}"],
                    points_world_m=arrays[f"points_{i}"],
                    camera_origin_world_m=metadata["camera_origins_world_m"][i],
                )
                for i, name in enumerate(metadata["mapping_frame_ids"])
            ]
            for i, row in enumerate(rows):
                for key in ("photo_points_world_m", "photo_pixels", "photo_rgb"):
                    if f"{key}_{i}" in arrays:
                        row[key] = arrays[f"{key}_{i}"]
        return cls(rows)

    def localize(self, rgb, intrinsics, *, seed=20261212, minimum_inliers=12, reprojection_px=3.0):
        import cv2

        height, width = rgb.shape[:2]
        k = np.asarray(intrinsics, dtype=float)
        if (
            k.shape != (3, 3)
            or not np.isfinite(k).all()
            or min(k[0, 0], k[1, 1]) <= 0
            or not np.allclose(k[2], [0, 0, 1])
            or abs(k[0, 1]) > 1e-10
            or abs(k[1, 0]) > 1e-10
        ):
            raise ValueError("Use finite positive query intrinsics")
        pixels, descriptors = image_features(rgb, affine=True)
        if len(pixels) < minimum_inliers:
            return dict(
                localized=False, reason="insufficient query features", query_features=len(pixels)
            )
        matcher = cv2.BFMatcher(cv2.NORM_L2)
        offers, groups = [], []
        for source in self.landmarks:
            matches = matcher.knnMatch(
                descriptors, source["descriptors"], k=min(10, len(source["descriptors"]))
            )
            source_offers = []
            for pair in matches:
                if len(pair) < 2:
                    continue
                best = pair[0]
                # Affine views can describe the same physical landmark several
                # times. Ratio-test against a spatially distinct alternative.
                alternative = next(
                    (
                        candidate
                        for candidate in pair[1:]
                        if np.linalg.norm(
                            source["points_world_m"][candidate.trainIdx]
                            - source["points_world_m"][best.trainIdx]
                        )
                        > 0.04
                    ),
                    None,
                )
                if alternative is not None and best.distance < 0.75 * alternative.distance:
                    source_offers.append(
                        (
                            best.distance,
                            best.queryIdx,
                            source["points_world_m"][best.trainIdx],
                            source["id"],
                        )
                    )
            groups.append(source_offers)
            offers.extend(source_offers)
        hypotheses = [
            self._pose_hypothesis(
                group, pixels, k, width, height, seed, minimum_inliers, reprojection_px
            )
            for group in [*groups, offers]
            if len(group) >= minimum_inliers
        ]
        if not hypotheses:
            return dict(
                localized=False,
                reason="insufficient unambiguous map matches",
                query_features=len(pixels),
                matches=len(offers),
            )
        accepted = [result for result in hypotheses if result["localized"]]
        best = max(
            accepted or hypotheses,
            key=lambda result: (result.get("inliers", 0), result.get("image_support_fraction", 0)),
        )
        best = dict(best, hypotheses_tested=len(hypotheses))
        best["feature_support_statistics_scope"] = "SIFT/PnP pose before optional RGB refinement"
        if best["localized"]:
            from .room_photometric_pose import refine_rgb_pose

            references = [row for row in self.landmarks if "photo_points_world_m" in row]
            choices = []
            # Repeated patterns can give the wrong pose more SIFT inliers than
            # the right one. Compare independently supported hypotheses using
            # mapped RGB, never query depth or a query pose. Bound the work.
            shortlist = sorted(accepted, key=lambda row: -row["inliers"])[:4]
            for hypothesis in shortlist:
                if hypothesis["inliers"] < 0.4 * best["inliers"]:
                    continue
                initial = np.asarray(hypothesis["camera_to_world_cv"])
                nearest = sorted(
                    references,
                    key=lambda row: np.linalg.norm(
                        np.asarray(row["camera_origin_world_m"]) - initial[:3, 3]
                    ),
                )[:2]
                for reference in nearest:
                    refined, quality = refine_rgb_pose(rgb, k, initial, reference)
                    pose = initial if refined is None else refined
                    cost = (
                        quality.get("initial_median_rgb_error")
                        if refined is None
                        else quality.get("final_median_rgb_error")
                    )
                    if (
                        cost is not None
                        and np.all(pose[:3, 3] >= self.low)
                        and np.all(pose[:3, 3] <= self.high)
                    ):
                        candidate = dict(hypothesis)
                        candidate["sift_camera_to_world_cv"] = initial.tolist()
                        candidate["camera_to_world_cv"] = pose.tolist()
                        candidate["photometric_refinement"] = quality
                        choices.append((cost, candidate, reference["id"]))
            if choices:
                _, selected, _ = min(choices, key=lambda row: row[0])
                best.update(selected)
                best["photometric_pose_candidates"] = [
                    dict(
                        median_rgb_error=cost,
                        sift_inliers=value["inliers"],
                        reference_frame=reference,
                    )
                    for cost, value, reference in choices
                ]
                best["pose_selection"] = (
                    "lowest mapped RGB residual among bounded SIFT/PnP hypotheses"
                )
        return best

    def _pose_hypothesis(
        self, offers, pixels, k, width, height, seed, minimum_inliers, reprojection_px
    ):
        import cv2

        selected, seen = [], set()
        for offer in sorted(offers, key=lambda row: row[0]):
            location = tuple(np.rint(pixels[offer[1]] * 2).astype(int))
            if location not in seen:
                selected.append(offer)
                seen.add(location)
        if len(selected) < minimum_inliers:
            return dict(
                localized=False,
                reason="insufficient unambiguous map matches",
                query_features=len(pixels),
                matches=len(selected),
            )
        points = np.asarray([row[2] for row in selected], dtype=np.float64)
        # OpenCV keypoint coordinates put integer centres at (column,row), while
        # this capture contract puts centres at (column+.5,row+.5).
        observed = np.asarray([pixels[row[1]] + 0.5 for row in selected], dtype=np.float64)
        cv2.setRNGSeed(seed)
        solved, rvec, tvec, inliers = cv2.solvePnPRansac(
            points,
            observed,
            k,
            None,
            flags=cv2.SOLVEPNP_EPNP,
            iterationsCount=3000,
            reprojectionError=reprojection_px,
            confidence=0.999,
        )
        if not solved or inliers is None or len(inliers) < minimum_inliers:
            return dict(
                localized=False,
                reason="RANSAC pose lacks geometric support",
                matches=len(points),
                inliers=0 if inliers is None else len(inliers),
            )
        support = inliers.ravel()
        rvec, tvec = cv2.solvePnPRefineLM(points[support], observed[support], k, None, rvec, tvec)
        projected, _ = cv2.projectPoints(points, rvec, tvec, k, None)
        residual = np.linalg.norm(projected.reshape(-1, 2) - observed, axis=1)
        rotation, _ = cv2.Rodrigues(rvec)
        camera_points = points @ rotation.T + tvec.ravel()
        supported = (residual < reprojection_px) & (camera_points[:, 2] > 0.005)
        pose = np.eye(4)
        pose[:3, :3] = rotation.T
        pose[:3, 3] = -rotation.T @ tvec.ravel()
        bbox = np.ptp(observed[supported], axis=0) if supported.any() else [0, 0]
        coverage = float(np.prod(bbox) / (width * height))
        fraction = float(supported.mean())
        accepted = bool(
            supported.sum() >= minimum_inliers
            and fraction >= 0.25
            and coverage >= 0.02
            and np.all(pose[:3, 3] >= self.low)
            and np.all(pose[:3, 3] <= self.high)
        )
        result = dict(
            localized=accepted,
            reason="accepted" if accepted else "pose support or map-domain check failed",
            query_features=len(pixels),
            matches=len(points),
            inliers=int(supported.sum()),
            inlier_fraction=fraction,
            image_support_fraction=coverage,
            median_reprojection_error_px=float(np.median(residual[supported]))
            if supported.any()
            else None,
            reference_frames=sorted({selected[i][3] for i in np.flatnonzero(supported)}),
            used_query_depth=False,
            used_query_pose=False,
        )
        if accepted:
            result["camera_to_world_cv"] = pose.tolist()
        return result


def pose_error(estimated, reference):
    estimated, reference = np.asarray(estimated), np.asarray(reference)
    relative = estimated[:3, :3].T @ reference[:3, :3]
    angle = np.arccos(np.clip((np.trace(relative) - 1) / 2, -1, 1))
    return dict(
        translation_m=float(np.linalg.norm(estimated[:3, 3] - reference[:3, 3])),
        rotation_deg=float(np.rad2deg(angle)),
    )
