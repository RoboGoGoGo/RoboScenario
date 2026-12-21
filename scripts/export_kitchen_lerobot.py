"""Convert one verified kitchen split to local LeRobot v3 images and verify every row."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

REPO = "local/roboscenario-kitchen"
VIEWS = ("front", "wrist")


def frames(root, episodes):
    for number, row in enumerate(episodes):
        path = (root / row["file"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Episode outside kitchen dataset")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
                raise ValueError(f"Changed kitchen episode {path}")
        with np.load(path, allow_pickle=False) as f:
            data = dict(f)
        for i in range(row["pairs"]):
            yield (
                number,
                i,
                dict(
                    task=data["instruction"].item(),
                    action=data["action"][i].reshape(-1).astype(np.float32),
                    **{
                        "observation.state": np.concatenate((data["q"][i], data["v"][i])).astype(
                            np.float32
                        )
                    },
                    **{"observation.images." + view: data[view + "_rgb"][i] for view in VIEWS},
                ),
            )


def convert(root, output, split):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    root = root.resolve()
    doc = json.loads((root / "manifest.json").read_bytes())
    if doc["format"] != "roboscenario.kitchen-pairs/2" or output.exists():
        raise ValueError("Choose kitchen pairs and a fresh destination")
    episodes = [e for e in doc["episodes"] if e["split"] == split]
    if not episodes or any(
        Path(e["file"]).parts[0] != split or (split != "test" and e["reserved"]) for e in episodes
    ):
        raise ValueError("Invalid or empty kitchen split")
    joints = doc["joints"]
    features = {
        "action": dict(
            dtype="float32",
            shape=(25 * len(joints),),
            names=[f"effort_{i}_{j}" for i in range(25) for j in joints],
        ),
        "observation.state": dict(
            dtype="float32",
            shape=(2 * len(joints),),
            names=[f"{k}_{j}" for k in ("q", "v") for j in joints],
        ),
    }
    for view in VIEWS:
        features["observation.images." + view] = dict(
            dtype="image", shape=(160, 224, 3), names=["height", "width", "channel"]
        )
    ds = LeRobotDataset.create(
        REPO, fps=10, features=features, root=output, robot_type=doc["robot"], use_videos=False
    )
    for number, i, frame in frames(root, episodes):
        ds.add_frame(frame)
        if i + 1 == episodes[number]["pairs"]:
            ds.save_episode()
    ds.finalize()
    read = LeRobotDataset(REPO, root=output)
    if len(read) != sum(e["pairs"] for e in episodes):
        raise ValueError("LeRobot frame count mismatch")
    for index, (number, i, frame) in enumerate(frames(root, episodes)):
        actual = read[index]
        if (
            actual["task"] != frame["task"]
            or int(actual["episode_index"]) != number
            or int(actual["frame_index"]) != i
            or abs(float(actual["timestamp"]) - i / 10) > 1e-5
        ):
            raise ValueError(f"LeRobot episode alignment mismatch at {index}")
        for key in ("action", "observation.state"):
            np.testing.assert_array_equal(actual[key].numpy(), frame[key])
        for view in VIEWS:
            key = "observation.images." + view
            np.testing.assert_array_equal(
                (actual[key].permute(1, 2, 0) * 255).round().byte().numpy(), frame[key]
            )
    receipt = dict(
        split=split,
        episodes=len(episodes),
        verified_pairs=len(read),
        source_manifest_sha256=hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
        control_hz=250,
        effort_units=doc["effort_units"],
        chunk_shape=[25, len(joints)],
    )
    (output / "kitchen.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=("train", "validation", "test"), default="train")
    args = parser.parse_args()
    print(json.dumps(convert(args.root, args.output, args.split)))
