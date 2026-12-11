#!/usr/bin/env python3
"""Prepare the single checked current laundry lock extension; no installation."""

import argparse
import hashlib
import json
from pathlib import Path

from roboscenario import laundry_latched_release as gate
from roboscenario.laundry_latched_scene import resolve_latched_room


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mechanism", "room", "interactive", "browser", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    scene = resolve_latched_room()
    evidence = {}
    for name in ("mechanism", "room", "interactive", "browser"):
        path = getattr(args, name).resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Native laundry evidence must remain inside the checkout")
        evidence[name] = dict(path=str(path.relative_to(gate.ROOT)), sha256=gate.digest(path))
    release = dict(
        schema="roboscenario-laundry-latches-release-v1",
        native_backend="mujoco-4.1.0",
        source_scene_sha256=scene.provenance["parent_scene_sha256"],
        scene_sha256=scene.lock()["scene_sha256"],
        native_model_sha256=hashlib.sha256(scene.xml.encode()).hexdigest(),
        implementation_sha256=gate.implementation_hashes(),
        evidence=evidence,
        robot_grasp_qualified=False,
        wet_operation_qualified=False,
        textile_tumbling_qualified=False,
        scope="Current furnished laundry with native washer/dryer door locks, bounded spinning, incremental braking and deferred door opening after twenty stable stopped steps. Existing CAD assets and native towel controls are retained. No measured bolt break load, cloth tumbling or wet operation qualification.",
        recording=False,
        generated_episodes=0,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(release, indent=2) + "\n")
    gate.verify(path=args.output)
    print(
        json.dumps(dict(passed=True, candidate=str(args.output), installed=False, recording=False)),
        flush=True,
    )


if __name__ == "__main__":
    main()
