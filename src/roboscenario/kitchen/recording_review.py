"""Check complete kitchen recordings without recreating the simulation."""

import json

from ..lerobot_export import CAMERAS, CONTROL_HZ, FPS, TICKS
from ..room_rgbd_capture import local_file, sha256
from .review import SIZE, VIEWS


def check_recording(folder, summary):
    """Follow the hashes from the summary to the raw data and both demo formats.

    Only filenames constructed from the expected ticks and camera names are
    read. Include the final observation even though it has no next action.
    """

    def checked(name, digest):
        path = local_file(folder, name)
        if sha256(path) != digest:
            raise ValueError(f"Checksum mismatch in {name}")
        return path

    def read(name, digest):
        return json.loads(checked(name, digest).read_bytes())

    checked("replay.json", summary["replay_sha256"])
    doc = read("manifest.json", summary["capture_sha256"])
    checked("source/manifest.json", doc["source_sha256"])
    (trial,) = doc["trials"]
    checked("trajectory/000.npz", trial["trajectory_sha256"])
    base = "demo/kitchen/"
    index = json.loads(local_file(folder, base + "video/index.json").read_bytes())
    demo = read(base + "manifest.json", index["demo_sha256"])
    record = demo["trials"]["0"]
    cameras = record["cameras"]
    if (
        trial["control_hz"] != CONTROL_HZ
        or summary["steps"] <= 0
        or summary["steps"] % TICKS
        or demo["capture_sha256"] != summary["capture_sha256"]
        or demo["rate"] != FPS
        or demo["encoding"] != "jpg"
        or tuple(cameras) != VIEWS
        or set(index["videos"]) != set(VIEWS)
        or any((c["width"], c["height"]) != SIZE for c in cameras.values())
    ):
        raise ValueError("Expected a synchronized four-camera HD recording")
    for name in VIEWS:
        checked(f"{base}video/{name}.mp4", index["videos"][name])

    ticks = range(0, summary["steps"] + 1, TICKS)
    for t, frame, hd in zip(ticks, trial["frames"], record["frames"], strict=True):
        name = f"000/{t:06}.npz"
        if (
            frame["tick"] != t
            or frame["file"] != name
            or hd["tick"] != t
            or len(hd["sha256"]) != len(VIEWS)
            or set(frame["sensors"]) != set(CAMERAS)
        ):
            raise ValueError(f"Missing or mistimed camera samples at tick {t}")
        checked("observations/" + name, frame["observation_sha256"])
        checked("evaluation/" + name, frame["evaluation_sha256"])
        for camera in CAMERAS:
            pose = frame["sensors"][camera]["calibration"]["camera_to_world_cv"]
            if hd["poses"][camera] != pose:
                raise ValueError(f"{camera} pose disagrees with the policy at tick {t}")
        for i, digest in enumerate(hd["sha256"]):
            checked(f"{base}000/{t:06}-{i}.jpg", digest)
