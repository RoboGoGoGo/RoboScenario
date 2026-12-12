"""Server-native room images and controls, without sending 3D assets to clients."""

import argparse
import contextlib
import json
import math
import os
import sys
import time
from pathlib import Path


def open_native_room(room, mode, seed):
    # Reuse the independently checked controllers; do not change room physics.
    if room == "living-room":
        from .storage_scene import LAYOUT

        if mode == "manual":
            from .domestic import DomesticRoom

            view = DomesticRoom(room, seed, toys="scanned", source_pillows=True, layout=LAYOUT)
        else:
            from .household_live import HouseholdRobotView

            view = HouseholdRobotView(seed, assets="scanned", source_pillows=True, layout=LAYOUT)
    elif room == "bedroom":
        if mode == "manual":
            from .bedroom_current_materials import receipt
            from .bedroom_current_runtime import Bedroom

            receipt()
            view = Bedroom(seed)
        else:
            from .material_rover_view import MaterialRoverView

            view = MaterialRoverView(seed, current=True)
    elif room == "laundry":
        if mode == "manual":
            from .laundry_latched_release import verify
            from .room_server_laundry import ServerLaundryRoom

            verify()
            view = ServerLaundryRoom(seed)
        else:
            from .rover_optical_view import OpticalLaundryView

            view = OpticalLaundryView(seed, current=True)
    else:
        raise ValueError("Choose living-room, bedroom or laundry")
    # Match the existing model identity without loading the browser's glTF,
    # copying its mesh pose map, or hashing its unused gigabyte texture bundle.
    name = "living" if room == "living-room" else room
    release = json.loads(
        (
            Path(__file__).with_name("assets") / "room_detail" / (name + "-pbr-current.json")
        ).read_text()
    )
    actual = getattr(view, "native_model_sha256", None) or getattr(view, "identity", None)
    expected = release["manual_native_model_sha256" if mode == "manual" else "native_model_sha256"]
    if actual != expected:
        view.close()
        raise ValueError("The server worker differs from the current native room model")
    return view


def native_projection(view, *, room, mode):
    import copy
    from contextlib import nullcontext

    import mujoco

    if not hasattr(view, "_server_projection"):
        options = getattr(view, "options", None) or mujoco.MjvOption()
        options.geomgroup[3] = 0
        if room == "living-room":
            from .native_projection_331 import NativeProjection331 as Projection
        else:
            from .native_projection import NativeProjectionObserver as Projection
        view._server_projection = Projection(
            view.model, options, aspect=1.6 if mode == "manual" else 1.5
        )
    with getattr(view, "lock", nullcontext()):
        scratch = copy.copy(view.data)
        mujoco.mj_forward(view.model, scratch)
        if mode == "manual":
            camera = view.orbit or view.view
        else:
            camera = (
                "rover_front"
                if view.primary_camera == "front"
                else getattr(view, "orbit", None) or view.scene_camera
            )
        return view._server_projection.snapshot(scratch, camera)


def camera_pose(projection):
    """Derive an initial orbit from the exact server-rendered camera frustum."""
    import numpy as np

    eye = np.asarray(projection["position_m"], dtype=float)
    forward = -np.asarray(projection["rotation_matrix"], dtype=float)[:, 2]
    distance = float((0.8 - eye[2]) / forward[2]) if forward[2] < -0.05 else 2.0
    distance = float(np.clip(distance, 0.3, 10))
    target = eye + forward * distance
    target[2] = np.clip(target[2], 0.05, 2.6)
    offset = eye - target
    frustum = projection["frustum_m"]
    return dict(
        target=target.tolist(),
        distance=float(np.clip(np.linalg.norm(offset), 0.3, 12)),
        azimuth=math.degrees(math.atan2(offset[1], offset[0])) + 180,
        elevation=float(
            np.clip(-math.degrees(math.atan2(offset[2], np.linalg.norm(offset[:2]))), -85, -2)
        ),
        fovy=math.degrees(
            2 * math.atan((frustum["top"] - frustum["bottom"]) / (2 * projection["near_clip_m"]))
        ),
    )


def thin_frame(frame, *, room, mode, backend, startup_seconds=0, camera=None, projection=None):
    """Only images, controls and small camera metadata cross the client boundary."""
    result = {
        key: value
        for key, value in frame.items()
        if key not in ("pbr_pose", "pbr_projections", "pbr_identity", "pbr_primary_key")
    }
    projections = frame.get("pbr_projections", {})
    key = frame.get("pbr_primary_key") or (
        "front" if frame.get("primary_camera") == "front" else "scene"
    )
    projection = projection or projections.get(key) or projections.get("main")
    if projection and not frame.get("rendering"):
        result["server_camera"] = frame.get("room_camera") or camera or camera_pose(projection)
    identity = frame.get("pbr_identity", {})
    result["server_rendering"] = dict(
        schema="roboscenario-server-room-v1",
        room=room,
        mode=mode,
        backend=backend,
        rendering_location="server",
        transport="jpeg-in-json",
        hardware_accelerated=False if backend == "osmesa" else None,
        startup_seconds=startup_seconds,
        visual_pipeline="native MuJoCo OpenGL; distinct from the Three.js PBR presentation",
        source_visual_manifest_sha256=identity.get("artifact_manifest_sha256"),
        client_geometry_required=False,
    )
    result["continuous_scene_camera"] = True
    return result


def set_camera(view, value, *, room, mode):
    import mujoco
    import numpy as np

    from .room_camera import move_camera, validate_camera
    from .room_detail import keep_camera_below_ceiling
    from .room_observations import integration_state

    value = validate_camera(value)
    if mode == "manual" or room != "living-room":
        if mode == "robot":
            view.primary_camera = "scene"
        before = integration_state(view.model, view.data)
        result = move_camera(view, value)
        np.testing.assert_array_equal(before, integration_state(view.model, view.data))
        result["server_camera_native_state_unchanged"] = True
        return result
    # The living robot has its own render thread. Use its epoch/ready protocol
    # rather than rendering from, swapping, or stepping its executing data here.
    camera = mujoco.MjvCamera()
    camera.lookat[:] = value["target"]
    camera.distance, camera.azimuth, camera.elevation = (
        value["distance"],
        value["azimuth"],
        value["elevation"],
    )
    keep_camera_below_ceiling(camera)
    with view.lock:
        view.model.vis.global_.fovy = value["fovy"]
        view.orbit = view.scene_camera = camera
        view.primary_camera = "scene"
        view.render_epoch += 1
        view.ready.clear()
        view.render_event.set()
    if not view.ready.wait(15):
        raise RuntimeError("The server camera did not finish rendering")
    result = view.frame()
    if view.render_error:
        raise RuntimeError(view.render_error)
    result["room_camera"] = dict(value, distance=float(camera.distance))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room", choices=("living-room", "bedroom", "laundry"), required=True)
    parser.add_argument("--mode", choices=("manual", "robot"), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--current", action="store_true")
    parser.add_argument("--layout")
    parser.add_argument("--assets")
    parser.add_argument("--source-pillows", action="store_true")
    args = parser.parse_args(argv)
    view = None
    try:
        started = time.monotonic()
        with contextlib.redirect_stdout(sys.stderr):
            view = open_native_room(args.room, args.mode, args.seed)
        startup = time.monotonic() - started
        backend = os.environ.get("MUJOCO_GL", "osmesa")
        if backend not in ("osmesa", "egl"):
            raise ValueError("Choose osmesa or egl for headless server rendering")
        logged = set()
        for line in sys.stdin:
            received = time.monotonic()
            try:
                command = json.loads(line)
                if not isinstance(command, dict):
                    raise ValueError("Choose a room control object")
                with contextlib.redirect_stdout(sys.stderr):
                    if set(command) == {"camera_pose"}:
                        result = set_camera(
                            view, command["camera_pose"], room=args.room, mode=args.mode
                        )
                    elif (
                        command == {"action": "frame"}
                        and args.room == "living-room"
                        and args.mode == "manual"
                    ):
                        result = view.frame()
                    else:
                        result = view.command(command)
                    result.setdefault("time_s", float(view.data.time))
                    projection = native_projection(view, room=args.room, mode=args.mode)
                result = thin_frame(
                    result,
                    room=args.room,
                    mode=args.mode,
                    backend=backend,
                    startup_seconds=startup,
                    camera=command.get("camera_pose"),
                    projection=projection,
                )
                if backend == "egl" and os.environ.get("ROBOSCENARIO_VERIFIED_GPU"):
                    result["server_rendering"].update(
                        hardware_accelerated=True, renderer=os.environ["ROBOSCENARIO_VERIFIED_GPU"]
                    )
                event = "camera" if "camera_pose" in command else "frame"
                if event not in logged:
                    logged.add(event)
                    print(
                        f"Room {args.room} {args.mode} {backend} first {event} "
                        f"startup={startup:.3f}s request={time.monotonic() - received:.3f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                result.update(current=True, candidate=False, recording=False, generated_episodes=0)
            except (ValueError, TypeError, KeyError) as error:
                result = dict(error=str(error))
            print(json.dumps(result, allow_nan=False), flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))), flush=True)
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
