#!/usr/bin/env python3
"""Check scratch collision parity in the current material room, no episodes."""

import argparse
import json
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.bedroom_current_materials import resolve_room
from roboscenario.material_collision_geometry import update_collision_geometry
from roboscenario.material_rover_scene import MaterialRover


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    rover = MaterialRover(resolve_room())
    m = rover.model
    full, geometry = mujoco.MjData(m), mujoco.MjData(m)
    samples = []
    for displacement in (0, 0.01, -0.02, 0.03):
        full.qpos[:] = geometry.qpos[:] = rover.data.qpos
        full.qpos[rover.arm[0][1]] += displacement
        geometry.qpos[:] = full.qpos
        start = time.perf_counter()
        mujoco.mj_forward(m, full)
        full_wall = time.perf_counter() - start
        start = time.perf_counter()
        update_collision_geometry(m, geometry)
        geometry_wall = time.perf_counter() - start
        assert full.ncon == geometry.ncon
        for field in ("geom_xpos", "site_xpos", "flexvert_xpos"):
            np.testing.assert_array_equal(getattr(full, field), getattr(geometry, field))
        for first, second in zip(full.contact, geometry.contact):
            for field in ("geom", "flex", "dist", "pos", "frame"):
                np.testing.assert_array_equal(getattr(first, field), getattr(second, field))
        samples.append(
            dict(
                arm_offset_rad=displacement,
                native_contacts=full.ncon,
                full_forward_wall_s=full_wall,
                geometry_wall_s=geometry_wall,
                bit_exact=True,
            )
        )
    (args.output / "qualification.json").write_text(
        json.dumps(
            dict(
                passed=True,
                samples=samples,
                room_scene_sha256=rover.scene.lock()["scene_sha256"],
                scope="Position-stage geometry/contact parity only. Does not change live physics or qualify robot grasping.",
                generated_episodes=0,
                recording=False,
            ),
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(dict(passed=True, samples=samples)), flush=True)


if __name__ == "__main__":
    main()
