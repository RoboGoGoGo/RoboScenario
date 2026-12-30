"""Check a staged trio before adding its completed recordings to a local gallery."""

import argparse
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from roboscenario import workspace_runs
from roboscenario.kitchen.activities import ACTIVITIES
from roboscenario.kitchen.counter_review import ACTIONS, check_depth, validate_counter
from roboscenario.kitchen.diversity import validate_trio
from roboscenario.kitchen.recording_review import check_recording
from roboscenario.sensor_review import SensorReview


def publish(staging, gallery, ids, *, hardlink=False):
    sensors = SensorReview(staging)
    replays = [workspace_runs.read(staging, uid, sensors) for uid in ids]
    validate_trio(replays)
    if replays[0]["task"] in ACTIONS:
        validate_counter(replays)
        for uid, replay in zip(ids, replays, strict=True):
            check_depth(staging / "episodes" / uid, replay)
    episodes = gallery / "episodes"
    episodes.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=gallery) as folder:
        for uid, replay in zip(ids, replays, strict=True):
            if (episodes / uid).exists():
                raise FileExistsError(uid)
            if set(replay["videos"]) != {"room", "front", "onboard", "wrist"}:
                raise ValueError("Expected all four camera videos")
            workspace_runs.preview(staging, uid)
            if replay["task"] in ACTIVITIES:
                check_recording(staging / "episodes" / uid, replay)
            else:
                for name in replay["videos"]:
                    workspace_runs.video(staging, uid, name)
            shutil.copytree(
                staging / "episodes" / uid,
                Path(folder) / uid,
                copy_function=os.link if hardlink else shutil.copy2,
            )
        for uid in ids:
            (Path(folder) / uid).rename(episodes / uid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    parser.add_argument("gallery", type=Path)
    parser.add_argument("ids", nargs=3)
    parser.add_argument(
        "--hardlink",
        action="store_true",
        help="Share immutable recording files on the same filesystem",
    )
    args = parser.parse_args()
    publish(args.staging, args.gallery, args.ids, hardlink=args.hardlink)
