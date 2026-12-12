"""Bounded direct RGB pose refinement against mapped metric reference pixels."""

import numpy as np


def bilinear(image, pixels):
    height, width = image.shape[:2]
    x = np.clip(pixels[:, 0], 0, width - 1 - 1e-6)
    y = np.clip(pixels[:, 1], 0, height - 1 - 1e-6)
    ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
    dx, dy = x - ix, y - iy
    return (
        image[iy, ix] * (1 - dx[:, None]) * (1 - dy[:, None])
        + image[iy, ix + 1] * dx[:, None] * (1 - dy[:, None])
        + image[iy + 1, ix] * (1 - dx[:, None]) * dy[:, None]
        + image[iy + 1, ix + 1] * dx[:, None] * dy[:, None]
    )


def refine_rgb_pose(query_rgb, intrinsics, initial, reference):
    import cv2
    from scipy.optimize import least_squares

    pose = np.asarray(initial, dtype=float)
    k = np.asarray(intrinsics, dtype=float)
    points = reference["photo_points_world_m"]
    source_pixels = reference["photo_pixels"]
    height, width = query_rgb.shape[:2]

    def camera_pose(parameters):
        rotation, _ = cv2.Rodrigues(parameters[:3])
        result = pose.copy()
        result[:3, :3] = pose[:3, :3] @ rotation
        result[:3, 3] = pose[:3, 3] + pose[:3, :3] @ parameters[3:]
        return result

    def project(candidate, world):
        camera = (world - candidate[:3, 3]) @ candidate[:3, :3]
        z = np.maximum(camera[:, 2], 1e-6)
        pixels = np.column_stack(
            (k[0, 0] * camera[:, 0] / z + k[0, 2] - 0.5, k[1, 1] * camera[:, 1] / z + k[1, 2] - 0.5)
        )
        return pixels, camera[:, 2]

    projected, z = project(pose, points)
    selected = (
        (z > 0.05)
        & (projected[:, 0] >= 6)
        & (projected[:, 0] < width - 7)
        & (projected[:, 1] >= 6)
        & (projected[:, 1] < height - 7)
    )
    points, source_pixels = points[selected], source_pixels[selected]
    if len(points) < 200:
        return None, dict(
            accepted=False, reason="insufficient visible photometric landmarks", points=len(points)
        )
    if len(points) > 6000:
        indices = np.linspace(0, len(points) - 1, 6000).astype(int)
        points, source_pixels = points[indices], source_pixels[indices]
    parameters = np.zeros(6)
    diagnostics = []
    initial_error = None
    for sigma in (4.0, 2.0, 0.8):
        image = cv2.GaussianBlur(query_rgb.astype(np.float32) / 255, (0, 0), sigma)
        source = cv2.GaussianBlur(reference["photo_rgb"].astype(np.float32) / 255, (0, 0), sigma)
        expected = bilinear(source, source_pixels)

        def residual(delta):
            pixel, depth = project(camera_pose(delta), points)
            observed = bilinear(image, pixel)
            difference = observed - expected
            outside = (
                (depth <= 0.005)
                | (pixel[:, 0] < 0)
                | (pixel[:, 0] > width - 1)
                | (pixel[:, 1] < 0)
                | (pixel[:, 1] > height - 1)
            )
            overflow = (
                np.maximum(-pixel[:, 0], 0)
                + np.maximum(pixel[:, 0] - width + 1, 0)
                + np.maximum(-pixel[:, 1], 0)
                + np.maximum(pixel[:, 1] - height + 1, 0)
            ) / max(width, height)
            difference[outside] = 0.5 + overflow[outside, None]
            return difference.ravel()

        before = float(np.median(np.abs(residual(parameters))))
        optimized = least_squares(
            residual,
            parameters,
            bounds=(np.r_[[-0.12] * 3, [-0.3] * 3], np.r_[[0.12] * 3, [0.3] * 3]),
            loss="soft_l1",
            f_scale=0.035,
            max_nfev=60,
            ftol=1e-7,
            xtol=1e-7,
            gtol=1e-7,
        )
        parameters = optimized.x
        after = float(np.median(np.abs(residual(parameters))))
        diagnostics.append(
            dict(
                sigma_px=sigma,
                before_median_rgb_error=before,
                after_median_rgb_error=after,
                evaluations=optimized.nfev,
            )
        )
        if initial_error is None:
            initial_error = before
    final = camera_pose(parameters)
    # Compare the original and candidate with the same final-resolution cost.
    before = float(np.median(np.abs(residual(np.zeros(6)))))
    after = float(np.median(np.abs(residual(parameters))))
    accepted = bool(
        after < before - 1e-5
        and np.max(np.abs(parameters[:3])) < 0.119
        and np.max(np.abs(parameters[3:])) < 0.299
        and np.isfinite(final).all()
    )
    result = dict(
        accepted=accepted,
        points=len(points),
        reference_frame=reference["id"],
        initial_median_rgb_error=before,
        final_median_rgb_error=after,
        local_translation_delta_m=parameters[3:].tolist(),
        local_rotation_delta_rad=parameters[:3].tolist(),
        pyramid=diagnostics,
        query_depth_used=False,
        query_pose_used=False,
    )
    return final if accepted else None, result
