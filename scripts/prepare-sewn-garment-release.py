#!/usr/bin/env python3
"""Prepare one exact checked garment profile, without installing or recording."""

import argparse
import json
from pathlib import Path

from roboscenario import garment_profile as gate
from roboscenario.garment_appearance import checked_jersey_surface
from roboscenario.sewn_garment import read_garment
from roboscenario.sewn_garment_scene import RUNTIME, checked_runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handling", type=Path, required=True)
    parser.add_argument("--view", type=Path, required=True)
    parser.add_argument("--browser", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    runtime = checked_runtime()
    _, garment = read_garment()
    surface_folder, surface = checked_jersey_surface()
    evidence = {}
    for name in ("handling", "view", "browser"):
        path = getattr(args, name).resolve()
        if not path.is_relative_to(gate.ROOT):
            raise ValueError("Current garment evidence must remain inside this checkout")
        evidence[name] = dict(path=str(path.relative_to(gate.ROOT)), sha256=gate.digest(path))
    release = dict(
        schema="roboscenario-sewn-garment-release-v1",
        native_backend="mujoco-4.1.0",
        native_model_sha256=runtime["native_model_sha256"],
        native_timestep_s=runtime["native_timestep_s"],
        implementation_sha256=gate.implementation_hashes(),
        runtime_manifest_sha256=gate.digest(RUNTIME / "manifest.json"),
        evidence=evidence,
        garment=dict(
            mass_kg=garment["mass_kg"],
            openings=4,
            world_pins=0,
            source_surface_manifest_sha256=gate.digest(surface_folder / "manifest.json"),
            source_maps_resampled=surface["maps_resampled"],
        ),
        robot_grasp_qualified=False,
        room_integration_qualified=False,
        recording=False,
        generated_episodes=0,
        scope="Standalone native sewn cotton tee. Bounded manual hem lift, unsupported hold, gravity release, exact reset and separate inspection cameras. Constitutive calibration, robot fingers, wet cloth and furnished-room handling remain unqualified.",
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
