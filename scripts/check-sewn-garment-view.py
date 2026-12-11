#!/usr/bin/env python3
"""Check native and detailed garment inspection views without advancing physics."""

import argparse
import base64
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from roboscenario.sewn_garment_scene import SewnGarmentScene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    hashes = {}
    for name in (
        "sewn_garment_scene.py",
        "garment_appearance.py",
        "sewn_garment.py",
        "garment_grip.py",
        "garment_ramped_grip.py",
        "room_pbr.py",
        "native_snapshot.py",
    ):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    view = SewnGarmentScene()
    try:
        before = view.data.qpos.copy(), view.data.qvel.copy(), float(view.data.time)
        native_cache = {name: getattr(view.data, name).copy() for name in ("qacc", "qacc_warmstart", "efc_force")}
        views = {}
        for camera in ("scene", "material"):
            frame = view.command(dict(camera=camera))
            assert not frame["recording"]
            (args.output / (camera + "-native.jpg")).write_bytes(base64.b64decode(frame["image"]))
            views[camera] = dict(
                metrics=frame["metrics"], native_model_sha256=frame["native_model_sha256"]
            )
        detail = view.command(dict(action="detail"))
        (args.output / "material-detail.jpg").write_bytes(base64.b64decode(detail["image"]))
        assert (
            detail["rendering"]["native_state_unchanged"]
            and not detail["rendering"]["source_maps_resampled"]
        )
        np.testing.assert_array_equal(view.data.qpos, before[0])
        np.testing.assert_array_equal(view.data.qvel, before[1])
        assert view.data.time == before[2]
        for name, expected in native_cache.items():
            np.testing.assert_array_equal(getattr(view.data, name), expected)
        assert hashes == {
            name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
        }
        result = dict(
            passed=True,
            implementation_sha256=hashes,
            views=views,
            native_model_sha256=detail["native_model_sha256"],
            rendering=detail["rendering"],
            actual_native_geometry=True,
            executing_solver_caches_unchanged=True,
            source_normal_roughness_and_color_maps=True,
            current_room_promoted=False,
            robot_grasp_qualified=False,
            recording=False,
            generated_episodes=0,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(dict(passed=True, rendering=result["rendering"])), flush=True)
    finally:
        view.close()


if __name__ == "__main__":
    main()
