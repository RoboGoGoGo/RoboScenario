"""Optional cotton-jersey PBR snapshot of the actual native garment state."""

import base64
import hashlib
import io
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

from .native_snapshot import renderer_library


def checked_jersey_surface():
    surface = Path(__file__).with_name("assets") / "material_detail/cotton_jersey"
    manifest = json.loads((surface / "manifest.json").read_text())
    for name, record in manifest["source_maps"].items():
        if hashlib.sha256((surface / name).read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("The cotton-jersey source surface changed")
    return surface, manifest


def render_garment_snapshot(model, data, renderer):
    folder = renderer_library()
    if str(folder) not in sys.path:
        sys.path.append(str(folder))
    from PIL import Image

    from .room_pbr import RoomPathTracer

    surface, manifest = checked_jersey_surface()

    class JerseyPathTracer(RoomPathTracer):
        def surface_material(self, mid, rgba):
            if mid < 0 or self.model.material(mid).name != "cotton_jersey":
                return super().surface_material(mid, rgba)
            key = mid, tuple(rgba)
            if key in self.materials:
                return self.materials[key]
            if not np.allclose(rgba, [1, 1, 1, 1]):
                raise ValueError("Jersey snapshots retain the original untinted source maps")
            mi = self.mi
            uv = mi.ScalarTransform3f.scale(self.model.mat_texrepeat[mid].tolist())

            def bitmap(role, raw):
                return dict(
                    type="bitmap", filename=str(surface / manifest["maps"][role]), raw=raw, to_uv=uv
                )

            material = dict(
                type="principled",
                base_color=bitmap("color", False),
                roughness=bitmap("roughness", True),
            )
            shaded = dict(type="normalmap", normalmap=bitmap("normal", True), bsdf=material)
            self.materials[key] = mi.load_dict(dict(type="twosided", bsdf=shaded))
            return self.materials[key]

    camera = renderer.scene.camera[0]
    position = (camera.pos + renderer.scene.camera[1].pos) / 2
    fovy = math.degrees(
        2 * math.atan((camera.frustum_top - camera.frustum_bottom) / (2 * camera.frustum_near))
    )
    pose = position, position + camera.forward, camera.up, fovy
    before = data.qpos.copy(), data.qvel.copy(), float(data.time)
    started = time.monotonic()
    old_pythonpath = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(folder) + (os.pathsep + old_pythonpath if old_pythonpath else "")
    try:
        tracer = JerseyPathTracer(model, data, width=960, height=600)
        # Preserve the small knit pattern: the room denoiser smooths this weave
        # away at the inspection camera's pixel scale.
        rgb = tracer.render(spp=128, denoise=False, camera_pose=pose)
    finally:
        if old_pythonpath is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = old_pythonpath
    np.testing.assert_array_equal(data.qpos, before[0])
    np.testing.assert_array_equal(data.qvel, before[1])
    assert data.time == before[2]
    stream = io.BytesIO()
    Image.fromarray(rgb).save(stream, format="JPEG", quality=95)
    return dict(
        image=base64.b64encode(stream.getvalue()).decode(),
        rendering=dict(
            type="path-traced snapshot",
            samples=128,
            denoised=False,
            simulation_time_s=float(data.time),
            wall_seconds=time.monotonic() - started,
            source_maps_resampled=False,
            native_state_unchanged=True,
        ),
    )
