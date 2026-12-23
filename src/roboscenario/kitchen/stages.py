"""Index verified multi-trip exports by measured stage, separate from policy inputs."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256 as digest_bytes
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ..room_rgbd_capture import local_file, sha256
from . import batch, dataset, fruit_bowl, storage

FORMAT = "roboscenario.kitchen-stages/1"


def stages(info):
    outcome = info["outcome"]
    activity = outcome["activity"]
    events = outcome["events"]
    if not outcome["passed"] or info["steps"] % 25:
        raise ValueError("Expected a successful trial with complete action chunks")
    start = 0
    result = []

    def until(event, skill, item):
        nonlocal start
        stop = info["steps"] if event == "end" else events.get(event)
        if type(stop) is not int or not start < stop <= info["steps"]:
            raise ValueError(f"Missing or unordered activity event {event}")
        # A chunk belongs to the stage active at its pre-action observation.
        result.append(
            dict(
                skill=skill,
                item=item,
                event=event,
                start_tick=start,
                stop_tick=stop,
                start_pair=(start + 24) // 25,
                stop_pair=(stop + 24) // 25,
            )
        )
        start = stop

    if activity in fruit_bowl.MEALS:
        until("handle", "grasp_handle", "refrigerator")
        until("opened", "open", "refrigerator")
        foods = sorted(fruit_bowl.MEALS[activity], key=lambda n: events.get(n + "_lift", -1))
        for item in foods:
            until(item + "_lift", "pick", item)
            until(item + "_extracted", "extract", item)
            until(item + "_arrived", "carry", item)
            until(item + "_settled", "place", item)
            if activity in fruit_bowl.LEFT:
                result[-1]["destination"] = fruit_bowl.vessel(activity, item)
            until(item + "_returned", "return", "refrigerator")
        until("regrasp", "grasp_handle", "refrigerator")
        until("closed", "close", "refrigerator")
        until("end", "release_handle", "refrigerator")
    else:
        if activity == "empty_drawer":
            until("handle", "grasp_handle", "drawers")
            until("drawer_open", "open", "drawers")
        order = storage.pickup_order(activity, info["item"], info["items"])
        for i, item in enumerate(order, 1):
            prefix = f"trip_{i}_"
            until(prefix + "lift", "approach_and_pick", item)
            until(prefix + "turned", "turn_with_load", item)
            until(prefix + "above", "carry", item)
            until(prefix + "settled", "place", item)
        until("end", "withdraw", order[-1])
    return result


def audit_actions(data, trace, info):
    """Compare the exported control chunks to the trajectory independently of compression."""
    with np.load(data, allow_pickle=False) as demo, np.load(trace, allow_pickle=False) as source:
        actions = demo["action"]
        expected = (info["steps"] // 25, 25, len(info["joints"]))
        if (
            actions.shape != expected
            or not np.isfinite(actions).all()
            or not np.array_equal(actions.reshape(info["steps"], -1), source["effort"])
            or demo["instruction"].item() != info["instruction"]
        ):
            raise ValueError(f"Changed action sequence or instruction in {data}")
        return digest_bytes(actions.astype("<f8", copy=False).tobytes()).hexdigest()


def summarize(rows):
    commands = defaultdict(Counter)
    actions = defaultdict(list)
    for e in rows:
        commands[e["task"]][e["split"]] += 1
        if "action_sha256" in e:
            actions[e["action_sha256"]].append(e)
    duplicates = []
    for group in actions.values():
        if len({row["split"] for row in group}) > 1:
            raise ValueError(f"Repeated action sequence across splits in {group[0]['file']}")
        if len(group) > 1:
            duplicates.append([row["file"] for row in group])
    return dict(
        commands=len(commands),
        commands_in_all_splits=sum(
            {"train", "validation", "test"} <= set(splits) for splits in commands.values()
        ),
        per_split=dict(Counter(e["split"] for e in rows)),
        command_splits={k: dict(v) for k, v in sorted(commands.items())},
        repeated_actions=duplicates,
    )


def build(root, *, verify_actions=False):
    episodes = {}
    starts = {}
    for path in sorted(root.glob("*-pairs/manifest.json")):
        manifest = batch._read(path)
        if manifest.get("format") != "roboscenario.kitchen-pairs/2":
            continue
        exported = manifest["episodes"]
        if not any(
            e["task"] in fruit_bowl.MEALS
            or storage.PROFILES.get(e["task"], "").split("_")[0] in storage.ROUTES
            for e in exported
        ):
            continue
        source = root / path.parent.name.removesuffix("-pairs")
        if (manifest["control_hz"], manifest["observation_hz"]) != (250, 10):
            raise ValueError(f"Unexpected clock at {path}")
        for row, e in zip(dataset.eligible(source), exported, strict=True):
            folder = source / batch.name(row) / "source"
            info = batch._read(local_file(folder, "manifest.json"))
            digest = row["sha256"]
            data = local_file(path.parent, e["file"])
            if (
                any(row[k] != e[k] for k in ("task", "start", "seed", "split", "pairs"))
                or any(row[k] != info[k] for k in ("task", "item", "seed", "outcome", "sha256"))
                or info["steps"] != 25 * row["pairs"]
                or digest != e["source_sha256"]
                or sha256(data) != e["sha256"]
                or sha256(local_file(folder, "trace.npz")) != digest
            ):
                raise ValueError(f"Export disagrees with source at {data}")
            if starts.setdefault(e["start"], e["split"]) != e["split"]:
                raise ValueError(f"Shared start across splits at {path}")
            episode = dict(
                task=e["task"],
                activity=info["outcome"]["activity"],
                instruction=info["instruction"],
                split=e["split"],
                seed=e["seed"],
                pairs=e["pairs"],
                source_sha256=digest,
                sha256=e["sha256"],
                stages=stages(info),
            )
            if verify_actions:
                episode["action_sha256"] = audit_actions(
                    data, local_file(folder, "trace.npz"), info
                )
            file = data.relative_to(root.resolve()).as_posix()
            if digest in episodes:
                if any(episodes[digest][k] != v for k, v in episode.items()):
                    raise ValueError(f"Conflicting labels for {file}")
                continue
            episodes[digest] = dict(file=file, **episode)
    rows = list(episodes.values())
    return dict(
        format=FORMAT,
        control_hz=250,
        observation_hz=10,
        starts=len(starts),
        demos=len(rows),
        pairs=sum(e["pairs"] for e in rows),
        per_activity=dict(Counter(e["activity"] for e in rows)),
        actions_checked=verify_actions,
        **summarize(rows),
        episodes=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"))
    parser.add_argument(
        "--verify-actions",
        action="store_true",
        help="Compare exports with recorded efforts and detect repeated sequences across splits",
    )
    args = parser.parse_args()
    output = args.root / "activity-index.json"
    if output.exists() and batch._read(output).get("format") != FORMAT:
        parser.error(f"Unrecognized index at {output}")
    report = build(args.root, verify_actions=args.verify_actions)
    with TemporaryDirectory(dir=args.root) as tmp:
        path = Path(tmp) / output.name
        path.write_text(json.dumps(report, indent=2) + "\n")
        path.replace(output)
    print(json.dumps({k: v for k, v in report.items() if k not in ("episodes", "command_splits")}))


if __name__ == "__main__":
    main()
