#!/usr/bin/env python3
"""Prepare the evidenced current detailed-bedroom release without installing it."""

import argparse
import json
from pathlib import Path

from roboscenario import bedroom_current_materials, material_rover_release
from roboscenario import bedroom_pbr_release as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pose","robot-native","manual-native","browser","assets-browser","switch-browser","switch-visuals","artifact","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    robot = material_rover_release.verify()
    manual = bedroom_current_materials.receipt()

    def reference(path):
        path = path.resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Keep qualification evidence in this checkout")
        return dict(path=str(path.relative_to(gate.ROOT)),sha256=gate.digest(path))

    artifact = args.artifact.resolve()
    if not artifact.is_relative_to(gate.ROOT):
        raise ValueError("Keep qualified native assets in this checkout")
    release = dict(
        schema="roboscenario-bedroom-pbr-release-v1",native_backend="mujoco-4.1.0",
        scene_sha256=robot["scene_sha256"],native_model_sha256=robot["native_model_sha256"],
        manual_native_model_sha256=manual["native_model_sha256"],
        parent_robot_release_sha256=gate.digest(material_rover_release.RELEASE),
        parent_manual_release_sha256=gate.digest(bedroom_current_materials.RELEASE),
        implementation_sha256=gate.implementation_hashes(),
        artifact=dict(path=str(artifact.relative_to(gate.ROOT)),manifest_sha256=gate.digest(artifact/"manifest.json"),qualification_sha256=gate.digest(artifact.parent/"qualification.json"),validation_sha256=gate.digest(artifact/"khronos-validation.json")),
        evidence={name:reference(getattr(args,name)) for name in ("pose","robot_native","manual_native","browser","assets_browser","switch_browser")},
        switch_visuals=reference(args.switch_visuals),
        preview=reference(args.manual_native.parent/"preview.json"),
        source_visual_decimation=False,robot_grasp_qualified=False,physical_material_calibrated=False,
        real_time_execution_qualified=False,sewn_garment_qualified=False,
        scope="Full source visual geometry and original map resolution, authored 4K wood/plaster materials, exact native preview/manual/rover observations and camera frusta, native wardrobe linen and phone cord, unchanged asset/fixture controls. Other fabrics remain rigid. Robot material grasp, complete navigation, measured optics/materials and real-time execution remain unqualified.",
        recording=False,generated_episodes=0,
    )
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release,indent=2)+"\n")
    gate.verify(path=args.output)
    print(json.dumps(dict(passed=True,candidate=str(args.output),installed=False,recording=False)))


if __name__ == "__main__":
    main()
