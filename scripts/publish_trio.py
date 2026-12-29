"""Check a staged trio before adding its completed recordings to a local gallery."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from roboscenario import workspace_runs
from roboscenario.kitchen.diversity import validate_trio
from roboscenario.sensor_review import SensorReview


def publish(staging, gallery, ids):
    sensors = SensorReview(staging)
    replays = [workspace_runs.read(staging, uid, sensors) for uid in ids]
    validate_trio(replays)
    episodes = gallery / "episodes"
    episodes.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=gallery) as folder:
        for uid, replay in zip(ids, replays, strict=True):
            if (episodes / uid).exists():
                raise FileExistsError(uid)
            if set(replay["videos"]) != {"room", "front", "onboard", "wrist"}:
                raise ValueError("Expected all four camera videos")
            workspace_runs.preview(staging, uid)
            for name in replay["videos"]:
                workspace_runs.video(staging, uid, name)
            shutil.copytree(staging / "episodes" / uid, Path(folder) / uid)
        for uid in ids:
            (Path(folder) / uid).rename(episodes / uid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    parser.add_argument("gallery", type=Path)
    parser.add_argument("ids", nargs=3)
    args = parser.parse_args()
    publish(args.staging, args.gallery, args.ids)
