"""Optional detailed snapshots of current native state and displayed camera."""

import base64
import importlib.util
import io
import math
import os
import sys
import time
from pathlib import Path


def renderer_library():
    return Path(
        os.environ.get(
            "ROBOSCENARIO_DETAIL_LIB",
            str(Path(__file__).resolve().parents[2] / "runs/detail-renderer/lib"),
        )
    )


def detailed_rendering_available():
    return (renderer_library() / "mitsuba").is_dir() or importlib.util.find_spec(
        "mitsuba"
    ) is not None


def render_native_snapshot(model, data, renderer, *, width=768, height=512, circular_rods=False):
    folder = renderer_library()
    if folder.is_dir() and str(folder) not in sys.path:
        sys.path.append(str(folder))
    try:
        import mitsuba  # noqa: F401

        from .room_pbr import RoomPathTracer
    except ImportError as exc:
        raise ValueError(
            "Install the optional detailed renderer with scripts/prepare-detail-renderer.sh."
        ) from exc
    from PIL import Image

    camera = renderer.scene.camera[0]
    position = (camera.pos + renderer.scene.camera[1].pos) / 2
    fovy = math.degrees(
        2 * math.atan((camera.frustum_top - camera.frustum_bottom) / (2 * camera.frustum_near))
    )
    pose = position, position + camera.forward, camera.up, fovy
    started = time.monotonic()
    try:
        tracer = RoomPathTracer(
            model, data, width=width, height=height, circular_rods=circular_rods
        )
        rgb = tracer.render(spp=32, denoise=True, camera_pose=pose)
    except Exception as exc:
        raise ValueError("Detailed rendering failed: " + str(exc)) from exc
    stream = io.BytesIO()
    Image.fromarray(rgb).save(stream, format="JPEG", quality=95)
    return dict(
        image=base64.b64encode(stream.getvalue()).decode(),
        rendering=dict(
            type="path-traced snapshot",
            samples=32,
            denoised=True,
            simulation_time_s=float(data.time),
            wall_seconds=time.monotonic() - started,
        ),
    )
