"""Continuous scene cameras for the existing household workers."""

import argparse
import contextlib
import json
import math
import sys

import numpy as np


def validate_camera(value):
    if not isinstance(value, dict) or set(value) != {
        "target",
        "distance",
        "azimuth",
        "elevation",
        "fovy",
    }:
        raise ValueError("Choose a valid scene camera.")

    def number(n, low, high):
        return type(n) in (int, float) and math.isfinite(n) and low <= n <= high

    target = value["target"]
    if not (
        isinstance(target, list)
        and len(target) == 3
        and all(number(n, -12, 12) for n in target)
        and number(target[2], 0.15, 2.75)
        and number(value["distance"], 0.3, 12)
        and number(value["azimuth"], -36000, 36000)
        and number(value["elevation"], -85, -2)
        and number(value["fovy"], 10, 100)
    ):
        raise ValueError("Keep the scene camera inside its viewing limits.")
    return value


def move_camera(room, value):
    import mujoco

    from .room_detail import keep_camera_below_ceiling

    value = validate_camera(value)
    camera = mujoco.MjvCamera()
    camera.lookat[:] = value["target"]
    camera.distance = value["distance"]
    camera.azimuth = value["azimuth"]
    camera.elevation = value["elevation"]
    height = 2.78
    for name in ("interior_ceiling", "laundry_ceiling"):
        try:
            ceiling = room.model.geom(name).id
        except KeyError:
            continue
        height = min(
            height, float(room.data.geom_xpos[ceiling, 2] - room.model.geom_size[ceiling, 2] - 0.06)
        )
        break
    keep_camera_below_ceiling(camera, height=height)
    room.orbit = camera
    room.model.vis.global_.fovy = value["fovy"]
    executing = room.data
    if not hasattr(room, "_camera_render_data"):
        room._camera_render_data = mujoco.MjData(room.model)
    scratch = room._camera_render_data
    if hasattr(mujoco, "mj_copyData"):
        mujoco.mj_copyData(scratch, room.model, executing)
    else:
        signature = mujoco.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mujoco.mj_stateSize(room.model, signature))
        mujoco.mj_getState(room.model, executing, state, signature)
        mujoco.mj_setState(room.model, scratch, state, signature)
        mujoco.mj_forward(room.model, scratch)
    room.data = scratch
    try:
        result = room.frame()
    finally:
        room.data = executing
    result["room_camera"] = dict(value, distance=float(camera.distance))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room", choices=("living-room", "bedroom", "laundry"), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--current", action="store_true", required=True)
    parser.add_argument("--layout")
    parser.add_argument("--assets", choices=("scanned", "authored"))
    parser.add_argument("--source-pillows", action="store_true")
    args = parser.parse_args()
    room = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            if args.room == "living-room":
                from .living_pbr_manual import PBRManualLiving as Room
            elif args.room == "bedroom":
                from .bedroom_pbr_manual import PBRManualBedroom as Room
            else:
                from .laundry_pbr_manual import PBRManualLaundry as Room
            room = Room(args.seed, current=True)
        for line in sys.stdin:
            try:
                value = json.loads(line)
                with contextlib.redirect_stdout(sys.stderr):
                    result = (
                        move_camera(room, value["camera_pose"])
                        if (isinstance(value, dict) and set(value) == {"camera_pose"})
                        else room.command(value)
                    )
                result.update(
                    current=True,
                    candidate=False,
                    recording=False,
                    generated_episodes=0,
                    continuous_scene_camera=True,
                )
            except (ValueError, TypeError, KeyError) as error:
                result = dict(error=str(error))
            print(json.dumps(result, allow_nan=False), flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))), flush=True)
    finally:
        if room is not None:
            room.close()


if __name__ == "__main__":
    main()
