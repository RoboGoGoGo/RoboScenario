"""Native scanned-body compression/recovery and matched unloaded control.

Checks every 1 ms native substep. Keeps only diagnostic metrics and optional
static images; creates no episodes, Workspace jobs, datasets or trajectories.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from roboscenario.soft_toy_scene import SoftToyScene


def report(**values):
    print(json.dumps(dict(**values, recording=False)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path)
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    profile = (
        dict(folder="runs/asset-candidates/teddy-soft-regular-grid-v1", cells=(2, 2, 2))
        if args.local
        else {}
    )
    if args.images:
        args.images.mkdir(parents=True, exist_ok=False)
    scene = SoftToyScene(**profile)
    initial = {key: getattr(scene.data, key).copy() for key in ("qpos", "qvel", "ctrl")}
    try:
        assert scene.model.nskin == 1 and scene.model.skin_facenum[0] == 97684
        assert scene.metrics()["pinned_nodes"] == 0
        scene.render()
        error = float(
            np.linalg.norm(
                scene.renderer.scene.skinvert.reshape(-1, 3)
                - scene.skin["vertices"]
                - scene.offset,
                axis=1,
            ).max()
        )
        assert error < 2e-6, error
        report(
            stage="original_skin",
            native_rest_max_error_m=error,
            triangles=int(scene.model.skin_facenum[0]),
            texture_size=scene.manifest["texture_size"],
        )
        scene.command({"action": "grip"})
        for _ in range(25):
            scene.advance(10)
        held = scene.frame()
        assert held["grip"]["phase"] == "held"
        baseline, compressed = scene.reference_height, held["metrics"]["central_height_m"]
        compression = baseline - compressed
        assert compression > 0.002
        assert held["metrics"]["platen_contact_force_N"] > 0.1
        if args.images:
            Image.fromarray(scene.render("material")).save(args.images / "compressed.png")
        report(stage="held", metrics=held["metrics"], compression_m=compression)
        before = {key: getattr(scene.data, key).copy() for key in ("qpos", "qvel", "ctrl")}
        time = scene.data.time
        a = scene.command({"camera": "material"})
        b = scene.command({"camera": "scene"})
        assert a["image"] != b["image"]
        for key, value in before.items():
            np.testing.assert_array_equal(value, getattr(scene.data, key))
        assert time == scene.data.time
        scene.command({"action": "release"})
        for _ in range(17):
            scene.advance(10)
        recovered = scene.frame()
        recovery = (recovered["metrics"]["central_height_m"] - compressed) / compression
        assert recovered["grip"]["phase"] == "released"
        assert recovery > 0.7 and recovered["metrics"]["platen_contact_force_N"] == 0
        assert recovered["metrics"]["minimum_tet_volume_ratio_global"] > 0
        if args.images:
            Image.fromarray(scene.render("material")).save(args.images / "recovered.png")
        report(stage="recovered", metrics=recovered["metrics"], recovery_fraction=recovery)
        scene.command({"action": "reset"})
        for key, value in initial.items():
            np.testing.assert_array_equal(value, getattr(scene.data, key))
        assert scene.data.time == 0 and scene.phase == "idle"
    finally:
        scene.close()
    control = SoftToyScene(**profile)
    try:
        for key, value in initial.items():
            np.testing.assert_array_equal(value, getattr(control.data, key))
        control.advance(10)
        for _ in range(9):
            control.advance(10)
        unloaded_height = control.metrics()["central_height_m"]
        peak_unloaded_compression = 0.0
        for _ in range(32):
            control.advance(10)
            peak_unloaded_compression = max(
                peak_unloaded_compression, unloaded_height - control.metrics()["central_height_m"]
            )
        assert peak_unloaded_compression < 0.0005, peak_unloaded_compression
        report(
            passed=True,
            compression_m=compression,
            recovery_fraction=recovery,
            matched_unloaded_max_compression_m=peak_unloaded_compression,
            exact_initial_state_match=True,
            native_substep_checks=True,
            camera_state_preserved=True,
            reset_exact=True,
            physical_calibration=False,
            robot_grasp_qualified=False,
        )
    finally:
        control.close()


if __name__ == "__main__":
    main()
