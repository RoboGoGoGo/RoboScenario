"""Portable calibrated RGB-D input for reconstruction and image localization.

This contract has no MuJoCo dependency. Depth is axial metres. Known poses are
mapping inputs; held-out query poses must only be used by the evaluator.
"""

import hashlib
import json
import re
from pathlib import Path

import numpy as np


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local_file(root, name):
    root = Path(root).resolve()
    relative = Path(name)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("Capture resources require paths inside the capture directory")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Missing or escaping capture resource: " + str(name))
    return path


def validate_calibration(calibration):
    width, height = calibration["width"], calibration["height"]
    if (
        type(width) is not int
        or type(height) is not int
        or not (16 <= width <= 4096 and 16 <= height <= 4096)
    ):
        raise ValueError("Use integer image dimensions between 16 and 4096")
    k = np.asarray(calibration["K"], dtype=float)
    transform = np.asarray(calibration["camera_to_world_cv"], dtype=float)
    if (
        k.shape != (3, 3)
        or transform.shape != (4, 4)
        or not (np.isfinite(k).all() and np.isfinite(transform).all())
    ):
        raise ValueError("Use finite pinhole intrinsics and a rigid metric camera pose")
    if (
        k[0, 0] <= 0
        or k[1, 1] <= 0
        or not np.allclose(k[2], [0, 0, 1])
        or (abs(k[0, 1]) > 1e-10 or abs(k[1, 0]) > 1e-10)
    ):
        raise ValueError("Use positive, unskewed pinhole intrinsics")
    rotation = transform[:3, :3]
    if not (
        np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-7)
        and abs(np.linalg.det(rotation) - 1) < 1e-7
        and np.allclose(transform[3], [0, 0, 0, 1])
    ):
        raise ValueError("Camera poses must be rigid right-handed transforms")
    near, far = calibration.get("near_clip_m", 0.005), calibration.get("far_clip_m", 30.0)
    if not np.isfinite([near, far]).all() or not 0 < near < far:
        raise ValueError("Use finite positive near/far distances")
    return width, height


def validate_frame(frame):
    width, height = validate_calibration(frame["calibration"])
    rgb, depth, mask = frame["rgb"], frame["depth_m"], frame["static_mask"]
    if rgb.shape != (height, width, 3) or rgb.dtype != np.uint8:
        raise ValueError("Capture RGB must be an H×W×3 uint8 array")
    if depth.shape != (height, width) or depth.dtype.kind != "f" or np.isinf(depth).any():
        raise ValueError("Capture depth must be floating axial metres; missing values are NaN")
    if mask.shape != depth.shape or mask.dtype != bool:
        raise ValueError("Capture static masks must be boolean and match depth")
    valid = np.isfinite(depth)
    if (depth[valid] <= 0).any():
        raise ValueError("Finite depth must be positive")
    return frame


def write_capture(output, frames, *, provenance):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    entries, names = [], set()
    for frame in frames:
        validate_frame(frame)
        name, split = frame["id"], frame["split"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in names:
            raise ValueError("Use distinct safe frame IDs")
        if split not in ("mapping", "development", "heldout"):
            raise ValueError("Declare mapping, development or heldout for every frame")
        names.add(name)
        payload = output / (name + ".npz")
        np.savez_compressed(
            payload, rgb=frame["rgb"], depth_m=frame["depth_m"], static_mask=frame["static_mask"]
        )
        entries.append(
            dict(
                id=name,
                split=split,
                file=payload.name,
                sha256=sha256(payload),
                calibration=frame["calibration"],
            )
        )
    if not entries or not any(row["split"] == "mapping" for row in entries):
        raise ValueError("A capture requires mapping frames")
    value = dict(
        schema="roboscenario-rgbd-capture-v1",
        metric_units="metres",
        pixel_centers="column+.5,row+.5; CV right/down/forward",
        depth="axial metres; NaN missing",
        provenance=provenance,
        frames=entries,
    )
    (output / "capture.json").write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    return value


def read_capture(folder, *, split=None):
    folder = Path(folder).resolve()
    manifest = json.loads((folder / "capture.json").read_text())
    if (
        manifest.get("schema") != "roboscenario-rgbd-capture-v1"
        or manifest.get("metric_units") != "metres"
    ):
        raise ValueError("Unsupported calibrated RGB-D capture")
    names, frames = set(), []
    for entry in manifest["frames"]:
        name = entry["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in names:
            raise ValueError("Invalid or duplicate capture frame ID")
        names.add(name)
        if entry["split"] not in ("mapping", "development", "heldout"):
            raise ValueError("Invalid capture split")
        # Validate all listed file identities, even when only loading one split.
        path = local_file(folder, entry["file"])
        if sha256(path) != entry["sha256"]:
            raise ValueError("Capture resource checksum mismatch: " + name)
        if split is not None and entry["split"] != split:
            continue
        with np.load(path, allow_pickle=False) as arrays:
            frame = dict(
                entry,
                rgb=arrays["rgb"],
                depth_m=arrays["depth_m"],
                static_mask=arrays["static_mask"],
            )
        frames.append(validate_frame(frame))
    if not frames:
        raise ValueError("The requested capture split is empty")
    return manifest, frames


def import_rgbd(source_manifest, output):
    """Import explicitly calibrated external RGB/depth images; never infer scale."""
    from PIL import Image

    source_manifest = Path(source_manifest).resolve()
    source = json.loads(source_manifest.read_text())
    if (
        source.get("schema") != "roboscenario-rgbd-import-v1"
        or source.get("pose_units") != "metres"
    ):
        raise ValueError("Declare the RGB-D import schema and metric pose units")
    frames = []
    for entry in source["frames"]:
        scale = entry["depth_units_per_metre"]
        if type(scale) not in (int, float) or not np.isfinite(scale) or scale <= 0:
            raise ValueError("Declare positive depth units per metre")
        rgb = np.asarray(
            Image.open(local_file(source_manifest.parent, entry["rgb"])).convert("RGB")
        )
        path = local_file(source_manifest.parent, entry["depth"])
        raw = (
            np.load(path, allow_pickle=False)
            if path.suffix == ".npy"
            else np.asarray(Image.open(path))
        )
        depth = np.asarray(raw, dtype=np.float32) / scale
        depth[(depth <= 0) | ~np.isfinite(depth)] = np.nan
        mask = (
            np.asarray(Image.open(local_file(source_manifest.parent, entry["static_mask"]))) > 0
            if entry.get("static_mask")
            else np.isfinite(depth)
        )
        k = entry["K"]
        calibration = dict(
            width=rgb.shape[1],
            height=rgb.shape[0],
            K=k,
            camera_to_world_cv=entry["camera_to_world_cv"],
            near_clip_m=entry.get("near_clip_m", 0.005),
            far_clip_m=entry.get("far_clip_m", 30.0),
            fovy_deg=float(np.rad2deg(2 * np.arctan(rgb.shape[0] / (2 * k[1][1])))),
            calibration="externally supplied; independent accuracy not established",
        )
        frames.append(
            dict(
                id=entry["id"],
                split=entry["split"],
                rgb=rgb,
                depth_m=depth,
                static_mask=mask,
                calibration=calibration,
            )
        )
    return write_capture(
        output,
        frames,
        provenance=dict(
            kind="external-calibrated-rgbd",
            input_manifest_sha256=sha256(source_manifest),
            source=source.get("source"),
            static_masks_supplied=all(row.get("static_mask") for row in source["frames"]),
            poses_estimated_by_this_pipeline=False,
            metric_scale_inferred=False,
        ),
    )
