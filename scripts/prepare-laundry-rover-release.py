#!/usr/bin/env python3
"""Prepare the qualified laundry rover capability, without installing it."""

import argparse
import json
from pathlib import Path

from roboscenario import laundry_latched_release
from roboscenario import laundry_rover_release as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "views", "browser", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    parent = laundry_latched_release.verify()
    native = json.loads(args.native.read_text())
    evidence = {}
    for name in ("native", "views", "browser"):
        path = getattr(args, name).resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Keep qualification evidence in this checkout")
        evidence[name] = dict(path=str(path.relative_to(gate.ROOT)), sha256=gate.digest(path))
    release = dict(
        schema="roboscenario-laundry-rover-release-v1",
        native_backend="mujoco-4.1.0",
        scene_sha256=parent["scene_sha256"],
        native_model_sha256=native["native_model_sha256"],
        implementation_sha256=gate.implementation_hashes(),
        parent_release_sha256=gate.digest(laundry_latched_release.RELEASE),
        robot_source_manifest_sha256=gate.digest(gate.ROOT / "runs/material-robots/laundry-rover-v1/manifest.json"),
        evidence=evidence,
        robot_grasp_qualified=False,
        full_navigation_qualified=False,
        wheel_dynamics_qualified=False,
        physical_camera_calibration_qualified=False,
        scope="Native rover base/Cartesian arm/finger teleoperation in the current CAD laundry, chassis-aware local floor guard, native rover and hand camera mounts, external Scene/orbit and solver-preserving rendering. No automatic task, robot textile grasp, full navigation, wheels, tipping, water or wet operation qualification.",
        recording=False,
        generated_episodes=0,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release, indent=2) + "\n")
    gate.verify(path=args.output)
    print(json.dumps(dict(passed=True, candidate=str(args.output), installed=False, recording=False)), flush=True)


if __name__ == "__main__":
    main()
