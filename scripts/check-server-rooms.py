#!/usr/bin/env python3
"""Measure native server workers in every household room, retaining image/control evidence."""

import argparse
import base64
import json
import os
import select
import subprocess
import time
from pathlib import Path


def exchange(child, value, timeout=120):
    started = time.monotonic()
    child.stdin.write(json.dumps(value).encode() + b"\n")
    child.stdin.flush()
    if not select.select([child.stdout], [], [], timeout)[0]:
        raise TimeoutError("The server room did not return a frame")
    line = child.stdout.readline(4_000_000)
    result = json.loads(line)
    if "unavailable" in result or "error" in result:
        raise RuntimeError(result)
    assert result["server_rendering"]["rendering_location"] == "server"
    assert not result["server_rendering"]["client_geometry_required"]
    assert not any(key.startswith("pbr_") for key in result)
    return result, dict(wall_seconds=time.monotonic() - started, response_bytes=len(line))


def retain_images(folder, packet):
    folder.mkdir(parents=True)
    if packet.get("image"):
        (folder / "scene.jpg").write_bytes(base64.b64decode(packet["image"], validate=True))
    for camera, view in packet.get("cameras", {}).items():
        (folder / (camera + ".jpg")).write_bytes(base64.b64decode(view["image"], validate=True))


def qualify(root, backend="auto"):
    checkout = Path(__file__).resolve().parents[1]
    root.mkdir(parents=True, exist_ok=False)
    results = []
    for room, seed in (("living-room", 4101), ("bedroom", 5101), ("laundry", 3101)):
        for mode in ("manual", "robot"):
            folder = root / room / mode
            folder.mkdir(parents=True)
            started = time.monotonic()
            value = dict(room=room, mode=mode, passed=False)
            child = None
            try:
                with (folder / "worker.log").open("wb") as log:
                    child = subprocess.Popen(
                        [
                            "bash",
                            str(checkout / "scripts/open-server-room.sh"),
                            "--room",
                            room,
                            "--mode",
                            mode,
                            "--seed",
                            str(seed),
                            "--current",
                        ],
                        cwd=checkout,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=log,
                        env={**os.environ, "ROBOSCENARIO_SERVER_GL": backend},
                    )
                initial, first = exchange(child, dict(action="frame"))
                rendering = initial["server_rendering"]
                if backend == "egl" and rendering.get("hardware_accelerated") is not True:
                    raise RuntimeError("No verified GPU renderer")
                retain_images(folder / "initial", initial)
                timings = []
                for _ in range(3):
                    packet, timing = exchange(child, dict(action="frame"))
                    timings.append(timing)
                if mode == "robot":
                    packet, _ = exchange(child, dict(primary_camera="scene"))
                    # The living renderer publishes asynchronously at its next
                    # sample. Poll for that sample rather than invent a pose.
                    deadline = time.monotonic() + 20
                    while "server_camera" not in packet and time.monotonic() < deadline:
                        packet, _ = exchange(child, dict(action="frame"))
                pose = dict(packet["server_camera"])
                pose["azimuth"] += 12
                previous_time = packet.get("time_s")
                moved, camera_timing = exchange(child, dict(camera_pose=pose))
                retain_images(folder / "moved-camera", moved)
                if mode == "manual" and not packet.get("simulation_running"):
                    assert moved.get("time_s") == previous_time, (
                        "An idle camera request advanced physics"
                    )
                if mode == "robot":
                    controlled, control_timing = exchange(
                        child, dict(drive=[0, 0, 0], arm=[0, 0, 0, 0, 0, 0], gripper=1)
                    )
                    assert controlled.get("physics_valid", True)
                    retain_images(folder / "controlled", controlled)
                else:
                    controlled, control_timing = exchange(child, dict(camera="left"))
                assert moved["server_camera"] != initial.get("server_camera")
                value.update(
                    passed=True,
                    first_frame=first,
                    repeated_frames=timings,
                    camera_request=camera_timing,
                    control_request=control_timing,
                    rendering=initial["server_rendering"],
                    native_model_sha256=initial.get("native_model_sha256")
                    or initial.get("model_sha256"),
                    image_bytes=len(json.dumps(initial)),
                    wall_seconds=time.monotonic() - started,
                    idle_camera_does_not_step_physics=mode == "manual"
                    and not packet.get("simulation_running"),
                )
                (folder / "initial-frame.json").write_text(json.dumps(initial, indent=2) + "\n")
                (folder / "camera-frame.json").write_text(json.dumps(moved, indent=2) + "\n")
                (folder / "control-frame.json").write_text(json.dumps(controlled, indent=2) + "\n")
            except (
                OSError,
                ValueError,
                AssertionError,
                KeyError,
                RuntimeError,
                TimeoutError,
            ) as error:
                value["error"] = repr(error)
            finally:
                if child is not None:
                    child.stdin.close()
                    try:
                        child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                    child.stdout.close()
            results.append(value)
            (folder / "qualification.json").write_text(json.dumps(value, indent=2) + "\n")
            print(
                json.dumps(
                    {
                        key: value.get(key)
                        for key in ("room", "mode", "passed", "error", "first_frame")
                    }
                ),
                flush=True,
            )
    campaign = dict(
        schema="roboscenario-server-rooms-qualification-v1",
        completed=True,
        passed=all(row["passed"] for row in results),
        rooms=results,
        requested_backend=backend,
        gpu_qualified=all(
            row["passed"] and row["rendering"].get("hardware_accelerated") is True
            for row in results
        ),
        browser_interaction_qualified=False,
    )
    (root / "campaign.json").write_text(json.dumps(campaign, indent=2) + "\n")
    return campaign


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backend", choices=("auto", "egl", "osmesa"), default="auto")
    args = parser.parse_args()
    result = qualify(args.output.resolve(), args.backend)
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
