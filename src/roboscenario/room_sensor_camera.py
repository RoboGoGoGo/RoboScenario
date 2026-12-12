"""Calibrated RGB and geometric rays without changing locked room renderers."""

import io
import os
import subprocess
import sys

import numpy as np


def make_camera(mi, pose, *, width, height, spp, near_clip, far_clip):
    position, target, up, fovy = pose
    return mi.load_dict(
        dict(
            type="perspective",
            to_world=mi.ScalarTransform4f.look_at(
                origin=position.tolist(), target=target.tolist(), up=up.tolist()
            ),
            fov=fovy,
            fov_axis="y",
            near_clip=near_clip,
            far_clip=far_clip,
            film=dict(
                type="hdrfilm",
                width=width,
                height=height,
                pixel_format="rgb",
                rfilter=dict(type="box"),
            ),
            sampler=dict(type="independent", sample_count=spp),
        )
    )


def render_camera(mi, scene, pose, *, width, height, spp, denoise, near_clip, far_clip):
    sensor = make_camera(
        mi, pose, width=width, height=height, spp=spp, near_clip=near_clip, far_clip=far_clip
    )
    color = np.zeros((height, width, 3), dtype=np.float32)
    for first in range(0, spp, 2):
        count = min(2, spp - first)
        color += np.asarray(mi.render(scene, sensor=sensor, spp=count, seed=first)) * count
    color /= spp
    if denoise:
        stream = io.BytesIO()
        np.savez(stream, color=np.ascontiguousarray(color))
        result = subprocess.run(
            [sys.executable, "-m", "roboscenario.render_denoise"],
            input=stream.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
            timeout=120,
            check=True,
        )
        color = np.load(io.BytesIO(result.stdout), allow_pickle=False)
    return np.array(
        mi.Bitmap(color).convert(mi.Bitmap.PixelFormat.RGB, mi.Struct.Type.UInt8, srgb_gamma=True)
    )
