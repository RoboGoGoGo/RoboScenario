#!/usr/bin/env python3
"""Prepare and verify the detailed living-room release without installing it."""

import argparse
import json
from pathlib import Path

from roboscenario import living_pbr_release as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("robot-native", "manual-native", "browser", "assets-browser", "switch-browser",
        "grasp-browser", "switch-visuals", "artifact", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()

    def reference(path):
        path = path.resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Keep qualification evidence in this checkout")
        return dict(path=str(path.relative_to(gate.ROOT)), sha256=gate.digest(path))

    native = json.loads(args.robot_native.read_text())
    manual = json.loads(args.manual_native.read_text())
    artifact = args.artifact.resolve()
    if not artifact.is_relative_to(gate.ROOT):
        raise ValueError("Keep full-detail native assets in this checkout")
    release = dict(schema="roboscenario-living-pbr-release-v1", native_backend="mujoco-3.3.1",
        scene_sha256=native["scene_sha256"], native_model_sha256=native["native_model_sha256"],
        manual_native_model_sha256=manual["native_model_sha256"],
        implementation_sha256=gate.implementation_hashes(),
        artifact=dict(path=str(artifact.relative_to(gate.ROOT)),
            manifest_sha256=gate.digest(artifact/"manifest.json"),
            qualification_sha256=gate.digest(artifact.parent/"qualification.json"),
            validation_sha256=gate.digest(artifact/"khronos-validation.json")),
        evidence={name:reference(getattr(args,name)) for name in ("robot_native", "manual_native",
            "browser", "assets_browser", "switch_browser", "grasp_browser")},
        preview=reference(args.manual_native.parent/"preview.json"),
        switch_visuals=reference(args.switch_visuals),
        source_visual_decimation=False, physical_material_calibrated=False,
        asynchronous_wall_timing_trajectory_parity_qualified=False,
        deformable_plush_qualified=False, real_time_execution_qualified=False,
        scope="Full source scans and native geometry with original map resolution, authored 4K wood/plaster, original MuJoCo 3.3.1 physical controllers and contacts. Native matched camera sample, full manual asset sweep, actual lamp/TV visuals and toy-car unsupported grasp/release checked. Existing three scanned rigid toy grasp choices retained; this release does not establish all-asset robot grasping, deformable plush, real-time execution, measured optics/materials or asynchronous trajectory parity.",
        recording=False, generated_episodes=0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release, indent=2)+"\n")
    gate.verify(path=args.output)
    print(json.dumps(dict(passed=True, candidate=str(args.output), installed=False, recording=False)))


if __name__ == "__main__":
    main()
