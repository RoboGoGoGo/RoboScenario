"""Reconstructed surface artifacts, conservative collision boxes and ray evaluation."""

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .room_rgbd_capture import sha256
from .room_rgbd_fusion import linear_to_srgb, srgb_to_linear


def export_surface(folder, mesh, boxes):
    """Write an OBJ with a baked RGB atlas and a portable static MJCF layer."""
    from PIL import Image

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    vertices, faces, colors = mesh["vertices"], mesh["faces"], mesh["colors"]
    if not len(faces) or not np.isfinite(vertices).all():
        raise ValueError("Export requires a finite nonempty reconstructed surface")
    np.savez_compressed(folder / "surface.npz", vertices=vertices, faces=faces, colors=colors)
    np.savez_compressed(
        folder / "collision.npz",
        **{k: boxes[k] for k in ("centers_m", "half_sizes_m", "grid_bounds")},
    )
    # Eight texels per triangle, with a one-texel gutter, preserve interpolated
    # fused vertex RGB without requiring a special simulator shader.
    tile = 8
    columns = int(np.ceil(np.sqrt(len(faces))))
    rows = int(np.ceil(len(faces) / columns))
    atlas = np.zeros((rows * tile, columns * tile, 3), dtype=np.uint8)
    yy, xx = np.mgrid[:tile, :tile]
    beta = np.maximum((xx + 0.5 - 1.5) / (tile - 3), 0)
    gamma = np.maximum((yy + 0.5 - 1.5) / (tile - 3), 0)
    alpha = np.maximum(1 - beta - gamma, 0)
    bary = np.stack((alpha, beta, gamma), axis=-1)
    bary /= bary.sum(axis=-1, keepdims=True)
    linear = srgb_to_linear(colors)
    for first in range(0, len(faces), 4096):
        stop = min(len(faces), first + 4096)
        painted = linear_to_srgb(np.einsum("hwc,ncd->nhwd", bary, linear[faces[first:stop]]))
        for i, index in enumerate(range(first, stop)):
            y, x = divmod(index, columns)
            atlas[y * tile : (y + 1) * tile, x * tile : (x + 1) * tile] = painted[i]
    Image.fromarray(atlas).save(folder / "surface.png")
    with (folder / "surface.obj").open("w") as stream:
        stream.write("# Metric RGB-D TSDF surface; appearance is baked capture colour.\n")
        for vertex in vertices:
            stream.write("v " + " ".join(format(float(v), ".9g") for v in vertex) + "\n")
        for index in range(len(faces)):
            y, x = divmod(index, columns)
            for u, v in ((1.5, 1.5), (tile - 1.5, 1.5), (1.5, tile - 1.5)):
                # OBJ V runs upward; PNG rows run downward.
                stream.write(
                    f"vt {(x * tile + u) / (columns * tile):.9g} {1 - (y * tile + v) / (rows * tile):.9g}\n"
                )
        for index, face in enumerate(faces):
            stream.write(
                "f "
                + " ".join(
                    f"{int(vertex) + 1}/{index * 3 + i + 1}" for i, vertex in enumerate(face)
                )
                + "\n"
            )
    root = ET.Element("mujoco", model="reconstructed_static_room")
    ET.SubElement(root, "compiler", angle="radian")
    ET.SubElement(root, "option", timestep=".002", gravity="0 0 -9.81")
    asset = ET.SubElement(root, "asset")
    ET.SubElement(asset, "mesh", name="reconstruction_surface", file="surface.obj")
    ET.SubElement(asset, "texture", name="reconstruction_rgb", type="2d", file="surface.png")
    ET.SubElement(
        asset,
        "material",
        name="reconstruction_material",
        texture="reconstruction_rgb",
        rgba="1 1 1 1",
    )
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(
        world,
        "geom",
        name="reconstruction_visual",
        type="mesh",
        mesh="reconstruction_surface",
        material="reconstruction_material",
        contype="0",
        conaffinity="0",
        group="1",
    )
    for i, (center, half) in enumerate(zip(boxes["centers_m"], boxes["half_sizes_m"])):
        ET.SubElement(
            world,
            "geom",
            name=f"reconstruction_contact_{i}",
            type="box",
            pos=" ".join(format(float(v), ".9g") for v in center),
            size=" ".join(format(float(v), ".9g") for v in half),
            contype="1",
            conaffinity="1",
            group="3",
            friction=".8 .005 .0001",
            rgba=".2 .7 .4 .3",
        )
    ET.indent(root)
    (folder / "model.xml").write_text(ET.tostring(root, encoding="unicode") + "\n")
    value = dict(
        schema="roboscenario-reconstructed-static-layer-v1",
        vertices=len(vertices),
        triangles=len(faces),
        collision_boxes=len(boxes["centers_m"]),
        occupied_voxels=boxes["occupied_voxels"],
        voxel_size_m=mesh["voxel_size_m"],
        truncation_m=mesh["truncation_m"],
        mapping_frame_ids=mesh["mapping_frame_ids"],
        surface_from="supplied calibrated RGB-D mapping frames only",
        collision_method=boxes["method"],
        collision_conservative_approximation=True,
        unknown_space_filled=False,
        watertight_room_claimed=False,
        appearance="baked fused capture RGB; not calibrated reflectance or a Gaussian splat",
        contact_material="authored friction .8 .005 .0001; not measured",
        files_sha256={p.name: sha256(p) for p in sorted(folder.iterdir()) if p.is_file()},
    )
    (folder / "surface.json").write_text(json.dumps(value, indent=2) + "\n")
    return value


class SurfaceRaycaster:
    def __init__(self, mesh):
        from .native_snapshot import renderer_library

        if str(renderer_library()) not in sys.path:
            sys.path.append(str(renderer_library()))
        import mitsuba as mi

        mi.set_variant("scalar_rgb")
        self.mi, self.mesh = mi, mesh
        shape = mi.Mesh("reconstructed_surface", len(mesh["vertices"]), len(mesh["faces"]))
        params = mi.traverse(shape)
        params["vertex_positions"] = np.asarray(mesh["vertices"], dtype=np.float32).ravel()
        params["faces"] = np.asarray(mesh["faces"], dtype=np.uint32).ravel()
        params.update()
        self.scene = mi.load_dict(dict(type="scene", surface=shape))
        self.colors = srgb_to_linear(mesh["colors"])

    def render(self, calibration):
        width, height = calibration["width"], calibration["height"]
        k = np.asarray(calibration["K"])
        transform = np.asarray(calibration["camera_to_world_cv"])
        eye, forward = transform[:3, 3], transform[:3, 2]
        depth = np.full((height, width), np.nan, np.float32)
        color = np.zeros((height, width, 3), np.float32)
        for row in range(height):
            for col in range(width):
                local = np.array(
                    [(col + 0.5 - k[0, 2]) / k[0, 0], (row + 0.5 - k[1, 2]) / k[1, 1], 1.0]
                )
                direction = transform[:3, :3] @ local
                direction /= np.linalg.norm(direction)
                cosine = float(np.dot(direction, forward))
                near = calibration.get("near_clip_m", 0.005)
                ray = self.mi.Ray3f(eye + direction * (near / cosine), direction)
                ray.maxt = (calibration.get("far_clip_m", 30.0) - near) / cosine
                hit = self.scene.ray_intersect_preliminary(ray)
                if not hit.is_valid():
                    continue
                depth[row, col] = float(hit.t) * cosine + near
                u, v = map(float, hit.prim_uv)
                colors = self.colors[self.mesh["faces"][int(hit.prim_index)]]
                color[row, col] = (1 - u - v) * colors[0] + u * colors[1] + v * colors[2]
        return dict(depth_m=depth, rgb=linear_to_srgb(color))


def evaluate_surface(raycaster, frame):
    predicted = raycaster.render(frame["calibration"])
    reference = frame["static_mask"] & np.isfinite(frame["depth_m"])
    overlap = reference & np.isfinite(predicted["depth_m"])
    if not reference.any():
        return dict(frame=frame["id"], passed=False, reason="no static reference depth"), predicted
    errors = np.abs(predicted["depth_m"][overlap] - frame["depth_m"][overlap])
    coverage = float(overlap.sum() / reference.sum())
    penalized = np.full(int(reference.sum()), 1.0, dtype=float)
    penalized[np.isfinite(predicted["depth_m"][reference])] = errors
    rgb_error = (predicted["rgb"].astype(float) - frame["rgb"])[reference]
    mse = float(np.mean(rgb_error**2))
    metrics = dict(
        frame=frame["id"],
        reference_static_pixels=int(reference.sum()),
        reconstructed_static_coverage=coverage,
        median_depth_error_m=float(np.median(errors)) if len(errors) else None,
        p95_depth_error_m=float(np.percentile(errors, 95)) if len(errors) else None,
        depth_rmse_with_one_metre_missing_penalty_m=float(np.sqrt(np.mean(penalized**2))),
        rgb_psnr_including_missing_pixels_db=float(10 * np.log10(255**2 / max(mse, 1e-12))),
        acceptance=dict(minimum_coverage=0.75, maximum_median_m=0.04, maximum_p95_m=0.12),
    )
    metrics["passed"] = bool(
        coverage >= 0.75
        and len(errors)
        and np.median(errors) <= 0.04
        and np.percentile(errors, 95) <= 0.12
    )
    return metrics, predicted
