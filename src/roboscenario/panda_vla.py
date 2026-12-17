"""Export or verify calibrated VLA data from matched RoboScenario Panda trials."""

import argparse
import json
from collections import Counter
from hashlib import sha256 as digest
from pathlib import Path

import numpy as np

from . import panda_physics as panda
from . import vla
from .camera_rig import PandaRig, View, panda_views
from .room_rgbd_capture import local_file, sha256


def _store(path, folder, key, arrays, expected):
    if expected is not None:
        recorded = vla._archive(path, folder, key, expected)
        if recorded.keys() != arrays.keys():
            raise ValueError(f"{key} {folder} channels changed")
        for name, array in arrays.items():
            if array.dtype != recorded[name].dtype or not np.array_equal(array, recorded[name]):
                raise ValueError(f"{key} {folder}/{name} replay mismatch")
        return expected
    file = path / folder / (key + ".npz")
    with file.open("xb") as stream:
        np.savez_compressed(stream, **arrays)
    return sha256(file)


def _episode(env, _camera, job):
    source, path, key, row, case, size, views, expected = job
    scene = case["layout"]
    data = vla._archive(source, ".", key, row["sha256"])
    panda.reset(env, scene)
    rig = PandaRig(env, scene["targets"], size, views)
    # Use the already verified state at every observation, including the
    # terminal one. No inverse kinematics, interpolation or teacher replanning.
    fields = ("q", "v", "object", "rotation")
    if "body_position" in data:
        fields += ("body_position", "body_rotation")
    frames = [rig.capture({k: data[k][t] for k in fields}) for t in range(panda.STEPS + 1)]
    streams = {k: np.stack([frame[k] for frame in frames]) for k in frames[0]}
    for i, view in enumerate(views):
        if view == panda_views(size)[0]:
            for k, source_key in (("rgb", "rgb"), ("depth_m", "depth"), ("instance", "instance")):
                if not np.array_equal(streams[k][:, i], data[source_key]):
                    raise ValueError(f"{key} front {k} differs from recorded observation")
    start = digest(b"".join(streams[k][0].tobytes() for k in sorted(streams))).hexdigest()
    trajectory = {k: data[k] for k in ("time", "action", *vla.PROPRIO)}
    trajectory["rgb"] = streams.pop("rgb")
    return key, {
        **row,
        "layout_split": case["split"],
        "view_start": start,
        "trajectory_sha256": _store(
            path,
            "trajectories",
            key,
            trajectory,
            expected["trajectory_sha256"] if expected else None,
        ),
        "evaluation_sha256": _store(
            path, "evaluation", key, streams, expected["evaluation_sha256"] if expected else None
        ),
    }


def _process(source, path, views, workers, previous):
    source, path = Path(source), Path(path)
    if previous is None and path.exists():
        raise FileExistsError(f"Choose a fresh export directory: {path}")
    raw = local_file(source, "manifest.json").read_bytes()
    source_hash = digest(raw).hexdigest()
    if previous is not None and previous["source_sha256"] != source_hash:
        raise ValueError("Source manifest changed")
    src = json.loads(raw)
    cfg = src["config"]
    if "camera" not in cfg or cfg.get("schema") != panda.SCHEMA:
        raise ValueError("Expected a native Panda transfer collection with calibrated cameras")
    size = cfg["size"]
    views = panda_views(size) if views is None else tuple(views)
    if not views or len(set(v.name for v in views)) != len(views):
        raise ValueError("Provide at least one view and unique names")
    # The Panda articulation is shared by all transfer layouts. Reject bad
    # attachment frames before any replay, file creation or worker startup.
    parents = panda._robot(None, panda.PHYSICS_HZ[0] // panda.CONTROL_HZ).articulation.body_names
    for view in views:
        if view.parent != "world" and view.parent not in parents:
            raise ValueError(f"Unknown Panda camera parent {view.parent!r}")
    cases = {c["id"]: c for c in cfg["cases"]}
    counts = Counter(c["split"] for c in cases.values())
    doc = {
        "format": vla.FORMAT,
        "source_sha256": source_hash,
        "contract": vla.CONTRACT,
        "schedule": {
            "seed": cfg["cases"][0]["seed"],
            "revision": cfg.get("scene_revision", 1),
            "layouts": {k: counts[k] for k in ("train", "development", "test")},
            "reserved_goal": cfg.get("reserved_goal"),
        },
        "size": size,
        "cameras": [v.description(size) for v in views],
    }
    # Verify all commands and their measured outcomes, including failures and
    # held-out trials, before selecting any examples. An error blocks export.
    panda.audit(source, replay=True, workers=workers)
    if sha256(source / "manifest.json") != source_hash:
        raise ValueError("Source changed during replay")
    if previous is None:
        path.mkdir(parents=True, exist_ok=False)
        for folder in ("trajectories", "evaluation"):
            (path / folder).mkdir()
    jobs = [
        (
            source,
            path,
            key,
            row,
            cases[row["case"]],
            size,
            views,
            previous["episodes"][key] if previous is not None else None,
        )
        for key, row in src["episodes"].items()
    ]
    episodes = panda.rendered_trials(
        _episode,
        jobs,
        size,
        doc["schedule"]["revision"],
        workers,
        pad_model=cfg.get("pad_compliance"),
        substeps=cfg["substeps"],
        workcell=cfg.get("workcell"),
        rotation_method=cfg.get("rotation_method", "frozen"),
    )
    doc["episodes"] = dict(episodes)
    vla._check_schedule(doc)
    if previous is None:
        # A partially rendered directory is never presented as a dataset.
        panda.atomic_json(path / "manifest.json", doc)
    elif json.loads(json.dumps(doc)) != previous:
        raise ValueError("Export metadata differs from source and replay")
    return vla.summary(doc)


def export(source, path, *, views=None, workers=1):
    """Replay a complete source collection and export all attempts with a fixed rig."""
    return _process(source, path, views, workers, None)


def audit(source, path, *, workers=1):
    """Check every output channel against replay, including recalculated wrist poses."""
    doc = vla.manifest(path)
    return _process(source, path, vla._views(doc), workers, doc)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario vla", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    coverage = sub.add_parser("coverage", help="Measure camera visibility on training transfers")
    coverage.add_argument("dataset", type=Path)
    coverage.add_argument("--min-pixels", type=int, default=8)
    for name, help_text in (
        ("export", "Replay Panda transfers and write synchronized camera and action data"),
        ("audit", "Replay the source and regenerate all views for comparison"),
    ):
        child = sub.add_parser(name, help=help_text)
        child.add_argument("source", type=Path, help="Panda transfer collection")
        child.add_argument("dataset", type=Path, help="VLA dataset directory")
        child.add_argument(
            "--workers", type=int, default=1, help="CPU replay and rendering workers"
        )
        if name == "export":
            child.add_argument("--rig", type=Path, help="JSON list of camera mounts in view order")
    args = parser.parse_args(argv)
    try:
        if args.command == "coverage":
            result = vla.coverage(args.dataset, min_pixels=args.min_pixels)
        elif args.command == "export":
            views = None
            if args.rig is not None:
                views = [View(**item) for item in json.loads(args.rig.read_text())]
            result = export(args.source, args.dataset, views=views, workers=args.workers)
        else:
            result = audit(args.source, args.dataset, workers=args.workers)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0
