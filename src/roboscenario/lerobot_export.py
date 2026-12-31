"""Convert saved kitchen observation/effort pairs to a local LeRobot v3 dataset."""

import argparse
import io
import json
import re
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

import numpy as np

from .kitchen import action_columns

FPS = 10
CONTROL_HZ = 250
TICKS = CONTROL_HZ // FPS
HEIGHT, WIDTH = 160, 224
CAMERAS = ("onboard", "wrist")
DEPTH_MIN_M, DEPTH_LIMIT_M = 0.01, 10.0


def _archives(path):
    """Read single episode ZIPs or a collection ZIP without extracting files."""
    paths = sorted(path.glob("*.zip")) if path.is_dir() else [path]
    for file in paths:
        with ZipFile(file) as archive:
            if "manifest.json" in archive.namelist():
                yield archive
            else:
                members = [m for m in archive.infolist() if m.filename.endswith(".zip")]
                if not members:
                    raise ValueError(f"No VLA episodes in {file}")
                for member in members:
                    with ZipFile(io.BytesIO(archive.read(member))) as episode:
                        yield episode


def _matches(row, revision, activities, tasks):
    if tasks and row.get("task") not in tasks:
        return False
    if activities:
        from .kitchen.activities import ACTIVITIES

        if row.get("task") not in ACTIVITIES:
            return False
    if revision is None:
        return True
    actual = ((row.get("runtime") or {}).get("roboassets") or {}).get("commit")
    return actual == revision if actual else revision == "unknown"


def _selected_archives(path, revision, *, activities=False, tasks=()):
    for archive in _archives(path):
        if (revision is None and not activities and not tasks) or _matches(
            json.loads(archive.read("manifest.json")), revision, activities, tasks
        ):
            yield archive


def _workspace(workspace, revision=None, *, activities=False, tasks=()):
    from . import workspace_runs

    collection = workspace / "pickups"
    for row in reversed(workspace_runs.history(collection)):
        if row["vla"] and _matches(row, revision, activities, tasks):
            yield workspace_runs.vla_pairs(collection, row["id"])


def _reported(workspace, path, revision, tasks):
    from . import routines, workspace_runs

    collection = workspace / "pickups"
    report = json.loads(path.read_bytes())
    entries = routines.recorded_stages(collection, report)
    if revision and revision != report["assets_revision"]:
        raise ValueError("Routine report does not match --assets-revision")
    absent = set(tasks) - {entry["task"] for entry in entries}
    if absent:
        raise ValueError(f"Tasks missing from routine report: {sorted(absent)}")
    for entry in entries:
        if tasks and entry["task"] not in tasks:
            continue
        meta, samples = workspace_runs.vla_pairs(collection, entry["episode"])
        if (
            meta["trial"] != entry["episode"]
            or meta["source_sha256"] != entry["capture_sha256"]
            or len(meta["pairs"]) != entry["observation_action_pairs"]
        ):
            raise ValueError("Recording changed during routine export")
        yield meta, samples


def _contract(meta):
    joints = meta["joints"]
    if (
        meta["format"] != "roboscenario.vla-pairs/1"
        or meta["passed"] is not True
        or meta["robot"] != "mobile_panda"
        or meta["action"] != "joint_effort"
        or meta["control_hz"] != CONTROL_HZ
        or sorted(meta["cameras"]) != list(CAMERAS)
        or not meta["pairs"]
        or not meta["instruction"].strip()
        or not meta["trial"]
        or len(joints) != 12
        or len(set(joints)) != len(joints)
    ):
        raise ValueError("Expected passing Mobile Panda pairs with onboard and wrist RGB-D")
    return joints


def _features(joints):
    state = [f"{key}.{j}" for key in ("q", "v") for j in joints]
    effort = [f"tick_{t:02d}.{j}" for t in range(TICKS) for j in joints]
    features = {
        "observation.state": dict(dtype="float32", shape=(len(state),), names=state),
        "action": dict(dtype="float32", shape=(len(effort),), names=effort),
    }
    for name in CAMERAS:
        for group, channels in (("images", 3), ("depth", 1)):
            feature = dict(
                dtype="video",
                shape=(channels, HEIGHT, WIDTH),
                names=["channels", "height", "width"],
            )
            if channels == 1:
                feature["info"] = {"is_depth_map": True}
            features[f"observation.{group}.{name}"] = feature
    return features


def _active_commands(archive, meta):
    """Check optional output mappings before copying them into LeRobot metadata."""
    if "action_mode" not in meta:
        return None
    expected = action_columns(
        meta["action_mode"], meta["joints"], torso_locked=meta.get("torso_locked", False)
    )
    if any(meta.get(key) != value for key, value in expected.items()):
        raise ValueError("Active command columns disagree with the action mode")
    # Keep the indices and joint names in LeRobot. The file itself belongs to
    # the pairs ZIP and its values are already present in the full commands.
    name = meta.pop("active_actions")
    active = np.load(io.BytesIO(archive.read(name)), allow_pickle=False)
    if active.shape != (len(meta["pairs"]) * TICKS, len(meta["active_indices"])):
        raise ValueError("Unexpected active command shape")
    return active


def _check_block(actions, meta, i, pair):
    if (pair["tick"], pair["end_tick"]) != (i * TICKS, (i + 1) * TICKS):
        raise ValueError(f"Nonconsecutive control interval at frame {i}")
    n = len(meta["joints"])
    if actions.shape != (TICKS, n) or actions.dtype.kind not in "fiu":
        raise ValueError(f"Expected {TICKS} efforts per joint at frame {i}")


def _efforts(archive, meta, i, pair, active=None):
    """Read one continuous native command block without reducing its precision."""
    actions = np.load(io.BytesIO(archive.read(pair["action"])), allow_pickle=False)
    _check_block(actions, meta, i, pair)
    if active is not None and not np.array_equal(
        actions[:, meta["active_indices"]], active[pair["tick"] : pair["end_tick"]]
    ):
        raise ValueError(f"Active commands differ from the replay at frame {i}")
    return actions


def _training_frame(meta, i, obs, actions):
    n = len(meta["joints"])
    frame = {"action": actions.astype(np.float32).ravel(), "task": meta["instruction"]}
    q, v = obs["q"], obs["v"]
    if q.shape != (n,) or v.shape != (n,):
        raise ValueError(f"Invalid joint state at frame {i}")
    frame["observation.state"] = np.concatenate((q, v), dtype=np.float32)
    if not all(np.isfinite(frame[k]).all() for k in ("action", "observation.state")):
        raise ValueError(f"Nonfinite state or effort at frame {i}")
    for name in CAMERAS:
        rgb, depth = obs[name + "_rgb"], obs[name + "_depth_m"]
        if rgb.shape != (HEIGHT, WIDTH, 3) or rgb.dtype != np.uint8:
            raise ValueError(f"Invalid {name} RGB at frame {i}")
        if depth.shape != (HEIGHT, WIDTH) or depth.dtype.kind != "f":
            raise ValueError(f"Invalid {name} depth at frame {i}")
        valid = np.isfinite(depth) & (depth >= DEPTH_MIN_M) & (depth <= DEPTH_LIMIT_M)
        frame[f"observation.images.{name}"] = rgb
        frame[f"observation.depth.{name}"] = np.where(valid, depth, 0).astype(np.float32)[None]
    return frame


def _frame(archive, meta, i, pair, active=None):
    actions = _efforts(archive, meta, i, pair, active)
    with np.load(io.BytesIO(archive.read(pair["observation"])), allow_pickle=False) as obs:
        return _training_frame(meta, i, obs, actions)


def _workspace_frames(meta, samples):
    for i, (pair, (obs, actions)) in enumerate(zip(meta["pairs"], samples, strict=True)):
        _check_block(actions, meta, i, pair)
        yield _training_frame(meta, i, obs, actions)


def _training_frames(episode):
    """Stream native observations directly, keeping ZIP-only validation on ZIP inputs."""
    if isinstance(episode, ZipFile):
        meta = json.loads(episode.read("manifest.json"))
        _contract(meta)
        active = _active_commands(episode, meta)
        frames = (_frame(episode, meta, i, pair, active) for i, pair in enumerate(meta["pairs"]))
    else:
        meta, samples = episode
        _contract(meta)
        frames = _workspace_frames(meta, samples)
    return meta, frames


def _writer(root, repo_id, joints):
    from lerobot.configs.video import DepthEncoderConfig, RGBEncoderConfig
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    return LeRobotDataset.create(
        repo_id=repo_id,
        root=root,
        robot_type="mobile_panda",
        fps=FPS,
        features=_features(joints),
        rgb_encoder=RGBEncoderConfig(vcodec="h264", crf=15, preset="veryfast"),
        depth_encoder=DepthEncoderConfig(
            depth_min=0.0,
            depth_max=DEPTH_LIMIT_M,
            use_log=False,
            preset="ultrafast",
            # Keep keyframes independently seekable across concatenated episodes.
            extra_options={
                "x265-params": "lossless=1:log-level=error:pools=1:open-gop=0:scenecut=0"
            },
        ),
        encoder_threads=2,
        # The SDK drops samples when a camera queue fills. Allow one full
        # five-minute rollout per stream, including travel and wash cycles.
        # Queues grow on demand and drain at each episode boundary.
        encoder_queue_maxsize=5 * 60 * FPS,
        streaming_encoding=True,
    )


def _check_video_lengths(root, frames):
    """Check the encoded MP4 samples independently of the SDK's row counts."""
    import av

    for camera in CAMERAS:
        for group in ("images", "depth"):
            key = f"observation.{group}.{camera}"
            count = 0
            for path in (root / "videos" / key).glob("chunk-*/file-*.mp4"):
                with av.open(str(path)) as video:
                    count += video.streams.video[0].frames
            if count != frames:
                raise ValueError(f"{key} has {count} video frames for {frames} training rows")


def _split_groups(episodes):
    """Keep retries, camera variants and identical action sequences in one partition."""
    parent = list(range(len(episodes)))

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, episode in enumerate(episodes):
        meta = episode["source"]
        keys = [("actions", episode["actions_sha256"])]
        start, task, seed = meta.get("start_group"), meta.get("task"), meta.get("seed")
        if isinstance(start, str) and start:
            keys.append(("start", start))
        if isinstance(task, str) and task and type(seed) is int:
            # A new recipe or asset can change the physical start hash
            # while preserving the task and its demonstration.
            keys.append(("recipe", task, seed))
        for key in keys:
            other = seen.setdefault(key, i)
            parent[root(i)] = root(other)

    groups = {}
    for i in range(len(episodes)):
        groups.setdefault(root(i), []).append(i)
    return list(groups.values())


def _write(episodes, root, repo_id):
    dataset = None
    sources = []
    seen = set()
    frames = 0
    try:
        for episode in episodes:
            meta, training = _training_frames(episode)
            joints = meta["joints"]
            if meta["trial"] in seen:
                raise ValueError(f"Duplicate trial {meta['trial']}")
            seen.add(meta["trial"])
            if dataset is None:
                joint_order = joints
                dataset = _writer(root, repo_id, joints)
            elif joints != joint_order:
                raise ValueError("Joint order differs between recordings")
            invalid = dict.fromkeys(CAMERAS, 0)
            actions = sha256()
            for frame in training:
                actions.update(frame["action"].astype("<f4", copy=False).tobytes())
                for name in CAMERAS:
                    invalid[name] += int(np.count_nonzero(frame[f"observation.depth.{name}"] == 0))
                dataset.add_frame(frame)
            dataset.save_episode()
            pairs = meta.pop("pairs")
            sources.append(
                dict(
                    episode_index=len(sources),
                    frames=len(pairs),
                    invalid_depth_pixels=invalid,
                    actions_sha256=actions.hexdigest(),
                    source=meta,
                )
            )
            frames += len(pairs)
            print(f"Episode {len(sources)} · {meta['trial']} · {frames} frames", file=sys.stderr)
    finally:
        if dataset is not None:
            dataset.finalize()
    if not sources:
        raise ValueError("No eligible kitchen recordings")
    info = json.loads((root / "meta/info.json").read_text())
    if (info["codebase_version"], info["total_episodes"], info["total_frames"]) != (
        "v3.0",
        len(sources),
        frames,
    ):
        raise ValueError("Unexpected LeRobot version or incomplete dataset")
    _check_video_lengths(root, frames)
    provenance = dict(
        repo_id=repo_id,
        control_hz=CONTROL_HZ,
        action_shape=[TICKS, len(joint_order)],
        action_order="tick,joint",
        state_order=["q", "v"],
        joints=joint_order,
        valid_depth_m=[DEPTH_MIN_M, DEPTH_LIMIT_M],
        invalid_depth_m=0,
        split_groups=_split_groups(sources),
        episodes=sources,
    )
    (root / "meta/roboscenario.json").write_text(
        json.dumps(provenance, indent=2, allow_nan=False) + "\n"
    )
    return dict(episodes=len(sources), frames=frames, control_ticks=frames * TICKS)


def export(episodes, output, repo_id="local/roboscenario-kitchens"):
    """Publish only a complete dataset, leaving the input and prior exports intact."""
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".lerobot-") as temporary:
        root = Path(temporary) / "dataset"
        counts = _write(episodes, root, repo_id)
        root.rename(output)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario lerobot", description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--workspace", type=Path, help="Workspace containing pickups/episodes")
    source.add_argument(
        "--pairs", type=Path, help="Native VLA episode ZIP, collection ZIP or ZIP directory"
    )
    parser.add_argument(
        "--assets-revision", help="Only export episodes from this full RoboAssets commit or unknown"
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--task",
        action="append",
        default=[],
        help="Only export this exact task ID. Repeat to include several tasks.",
    )
    selection.add_argument(
        "--activities",
        action="store_true",
        help="Only export tasks in the Kitchen activities gallery collection",
    )
    parser.add_argument(
        "--routine-report",
        type=Path,
        help="Export the exact workspace trials from a complete routine or household JSON report",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repo-id", default="local/roboscenario-kitchens")
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.assets_revision is not None and not re.fullmatch(
        r"[0-9a-f]{40}|unknown", args.assets_revision
    ):
        parser.error("--assets-revision requires a full 40-character commit or unknown")
    default = (
        args.checkout / "runs/workspace"
        if args.checkout
        else Path.home() / ".local/share/roboscenario"
    )
    workspace = (args.workspace or default).expanduser()
    if args.routine_report:
        if args.pairs or args.activities:
            parser.error(
                "--routine-report uses workspace trials and excludes --pairs and --activities"
            )
        episodes = _reported(
            workspace, args.routine_report.expanduser(), args.assets_revision, args.task
        )
    else:
        select = _selected_archives if args.pairs else _workspace
        episodes = select(
            args.pairs.expanduser() if args.pairs else workspace,
            args.assets_revision,
            activities=args.activities,
            tasks=args.task,
        )
    output = args.output.expanduser().absolute()
    try:
        counts = export(episodes, output, args.repo_id)
    except (BadZipFile, KeyError, ValueError, OSError, ImportError) as e:
        parser.error(str(e))
    print(json.dumps(dict(output=str(output), **counts)))
    return 0
