#!/usr/bin/env python3
"""Render the exact native laundry candidate and optional force-lifted towel."""

import argparse
import base64
import json
from pathlib import Path

from roboscenario.laundry_runtime import LaundryRoom
from roboscenario.native_snapshot import render_native_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lift-towel", action="store_true")
    parser.add_argument("--view", default="transfer")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    room = LaundryRoom(3101, release=args.release)
    try:
        room.view = args.view
        if args.lift_towel:
            room.command(dict(focus="towel_cream"))
            room.hands.pick()
        room.image(room.view)
        before = room.data.qpos.copy()
        simtime = float(room.data.time)
        result = render_native_snapshot(room.model, room.data, room.renderer, width=960, height=600)
        assert room.np.array_equal(before, room.data.qpos) and simtime == room.data.time
        (args.output / "snapshot.jpg").write_bytes(base64.b64decode(result.pop("image")))
        (args.output / "summary.json").write_text(
            json.dumps(
                dict(
                    **result,
                    scene_identity=room.scene_identity,
                    native_state=room.state(),
                    native_pose_unchanged_by_render=True,
                    recording=False,
                ),
                indent=2,
            )
            + "\n"
        )
        print(
            json.dumps(dict(passed=True, output=str(args.output), rendering=result["rendering"])),
            flush=True,
        )
    finally:
        room.close()


if __name__ == "__main__":
    main()
