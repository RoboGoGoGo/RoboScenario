#!/usr/bin/env python3
"""Prepare an evidenced native optical correction without changing the current room."""

import argparse
import json
from pathlib import Path

from roboscenario import laundry_rover_release as parent
from roboscenario import rover_optics_release as gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "views", "browser", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    base = parent.verify()
    native = json.loads(args.native.read_text())
    evidence = {}
    for name in ("native", "views", "browser"):
        path = getattr(args, name).resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Keep qualification evidence in this checkout")
        evidence[name] = dict(path=str(path.relative_to(gate.ROOT)), sha256=parent.digest(path))
    release = dict(
        schema="roboscenario-laundry-optics-release-v1",
        native_backend="mujoco-4.1.0",
        scene_sha256=base["scene_sha256"],
        parent_native_model_sha256=base["native_model_sha256"],
        native_model_sha256=native["native_model_sha256"],
        parent_release_sha256=parent.digest(parent.RELEASE),
        implementation_sha256=gate.implementation_hashes(),
        evidence=evidence,
        robot_grasp_qualified=False,
        hardware_camera_calibrated=False,
        scope="Authored native wrist camera with visible finger workspace and 5mm near clipping. Exact room and robot dynamics retained. No hardware calibration or robot material grasp qualification.",
        recording=False,
        generated_episodes=0,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release, indent=2) + "\n")
    gate.verify(path=args.output)
    print(json.dumps(dict(passed=True, candidate=str(args.output), installed=False, recording=False)))


if __name__ == "__main__":
    main()
