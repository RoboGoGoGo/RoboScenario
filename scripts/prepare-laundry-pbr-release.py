#!/usr/bin/env python3
"""Prepare the evidenced current detailed-room release without installing it."""

import argparse
import json
from pathlib import Path

from roboscenario import laundry_latched_release, rover_optics_release
from roboscenario import laundry_pbr_release as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("robot-native","manual-native","browser","assets-browser","artifact","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    robot = rover_optics_release.verify()
    manual = laundry_latched_release.verify()

    def reference(path):
        path = path.resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Keep qualification evidence in this checkout")
        return dict(path=str(path.relative_to(gate.ROOT)),sha256=gate.digest(path))

    artifact = args.artifact.resolve()
    if not artifact.is_relative_to(gate.ROOT):
        raise ValueError("Keep qualified native assets in this checkout")
    release = dict(
        schema="roboscenario-laundry-pbr-release-v1",native_backend="mujoco-4.1.0",
        scene_sha256=robot["scene_sha256"],native_model_sha256=robot["native_model_sha256"],
        manual_native_model_sha256=manual["native_model_sha256"],
        parent_optical_release_sha256=gate.digest(rover_optics_release.RELEASE),
        parent_manual_release_sha256=gate.digest(laundry_latched_release.RELEASE),
        implementation_sha256=gate.implementation_hashes(),
        artifact=dict(path=str(artifact.relative_to(gate.ROOT)),manifest_sha256=gate.digest(artifact/"manifest.json"),qualification_sha256=gate.digest(artifact.parent/"qualification.json"),validation_sha256=gate.digest(artifact/"khronos-validation.json")),
        evidence={name:reference(getattr(args,name)) for name in ("robot_native","manual_native","browser","assets_browser")},
        preview=reference(args.manual_native.parent/"preview.json"),
        source_visual_decimation=False,robot_grasp_qualified=False,physical_material_calibrated=False,
        real_time_execution_qualified=False,flowing_water_qualified=False,sewn_garment_qualified=False,
        scope="Full source visual geometry and original map resolution, authored architectural/CAD finishes, exact native preview/manual/rover observations and camera frusta, unchanged native asset/fixture controls. Other fabrics remain rigid. No robot textile grasp, wet operation, calibrated optical/material replica or real-time execution qualification.",
        recording=False,generated_episodes=0,
    )
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release,indent=2)+"\n")
    gate.verify(path=args.output)
    print(json.dumps(dict(passed=True,candidate=str(args.output),installed=False,recording=False)))


if __name__ == "__main__":
    main()
