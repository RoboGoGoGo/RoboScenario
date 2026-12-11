"""Check complete source skin parity at rest and optional native compression.

Writes diagnostic images and geometry metrics only; creates no robot episode,
dataset, Workspace job or training run.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from roboscenario.local_soft_toy_scene import LocalSoftToyScene
from roboscenario.room_pbr import RoomPathTracer
from roboscenario.soft_toy_scene import SoftToyScene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("bulk", "local"), default="bulk")
    parser.add_argument("--compress", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    scene = LocalSoftToyScene() if args.profile == "local" else SoftToyScene()
    tracer = None
    results = []
    try:
        for phase in ("rest", "compressed") if args.compress else ("rest",):
            if phase == "compressed":
                scene.command({"action": "grip"})
                while scene.phase != "held":
                    scene.advance(10)
            scene.render("material")
            signature = scene.mj.mjtState.mjSTATE_INTEGRATION
            before = np.empty(scene.mj.mj_stateSize(scene.model, signature))
            scene.mj.mj_getState(scene.model, scene.data, before, signature)
            clock = float(scene.data.time)
            if tracer is None:
                tracer = RoomPathTracer(scene.model, scene.data, width=768, height=512)
            started = time.monotonic()
            rgb = tracer.render("material", spp=32, denoise=True)
            elapsed = time.monotonic() - started
            np.testing.assert_array_equal(
                tracer.parameters["skin_0.vertex_positions"], scene.renderer.scene.skinvert
            )
            np.testing.assert_allclose(
                tracer.parameters["skin_0.vertex_normals"],
                tracer.skin_geometry(0)[1],
                rtol=0,
                atol=2e-7,
            )
            np.testing.assert_array_equal(
                np.asarray(tracer.parameters["skin_0.faces"]).reshape(-1, 3),
                scene.model.skin_face,
            )
            np.testing.assert_array_equal(
                np.asarray(tracer.parameters["skin_0.vertex_texcoords"]).reshape(-1, 2),
                scene.model.skin_texcoord,
            )
            after = np.empty_like(before)
            scene.mj.mj_getState(scene.model, scene.data, after, signature)
            np.testing.assert_array_equal(before, after)
            assert float(scene.data.time) == clock
            assert scene.model.nskinface == 97684 and not any(w.number for w in scene.data.warning)
            Image.fromarray(rgb).save(args.output / f"{phase}.png")
            result = dict(phase=phase, render_seconds=elapsed, simulation_time_s=clock)
            results.append(result)
            print(json.dumps(result), flush=True)
        receipt = dict(
            passed=True,
            profile=args.profile,
            results=results,
            source_visual_faces=int(scene.model.nskinface),
            all_native_positions_faces_uv_exact=True,
            physics_not_advanced_by_render=True,
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    finally:
        scene.close()


if __name__ == "__main__":
    main()
