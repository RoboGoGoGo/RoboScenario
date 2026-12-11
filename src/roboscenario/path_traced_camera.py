"""Shared CPU camera sampling and isolated denoising for native scene exporters."""

import io
import os
import subprocess
import sys

import numpy as np


def render_camera(mi, scene, pose, *, width, height, spp, denoise):
    position, target, up, fovy = pose
    sensor = mi.load_dict(
        {
            "type": "perspective",
            "to_world": mi.ScalarTransform4f.look_at(
                origin=position.tolist(),
                target=target.tolist(),
                up=up.tolist(),
            ),
            "fov": fovy,
            "fov_axis": "y",
            "film": {
                "type": "hdrfilm",
                "width": width,
                "height": height,
                "pixel_format": "rgb",
                "rfilter": {"type": "box"},
            },
            "sampler": {"type": "independent", "sample_count": spp},
        }
    )
    # Bound memory while retaining the requested sample count and geometry.
    image = np.zeros((height, width, 3), dtype=np.float32)
    for first in range(0, spp, 2):
        count = min(2, spp - first)
        image += np.asarray(mi.render(scene, sensor=sensor, spp=count, seed=first)) * count
    image /= spp
    color = np.ascontiguousarray(image)
    if denoise:
        # Keep the renderer's and denoiser's native threading runtimes apart.
        stream = io.BytesIO()
        np.savez(stream, color=color)
        result = subprocess.run(
            [sys.executable, "-m", "roboscenario.render_denoise"],
            input=stream.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
            timeout=120,
        )
        if result.returncode:
            raise RuntimeError(
                "CPU denoising failed: " + result.stderr.decode(errors="replace")[-2000:]
            )
        color = np.load(io.BytesIO(result.stdout), allow_pickle=False)
    return np.array(
        mi.Bitmap(color).convert(mi.Bitmap.PixelFormat.RGB, mi.Struct.Type.UInt8, srgb_gamma=True)
    )
