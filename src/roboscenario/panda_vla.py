"""Export or verify calibrated VLA data from matched RoboScenario Panda trials."""

import argparse
import json
import os
from collections import Counter
from hashlib import sha256 as digest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

import numpy as np

from . import panda_physics as panda
from . import vla, vla_libero
from .camera_rig import PandaRig, View, panda_views
from .room_rgbd_capture import local_file, sha256


class _Recording(NamedTuple):
    source: Path
    path: Path
    key: str
    size: int
    views: tuple[View, ...]
    expected: dict | None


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
    # A stopped writer must never leave a truncated archive under a final name.
    with TemporaryDirectory(dir=file.parent) as tmp:
        staged = Path(tmp) / "recording.npz"
        np.savez_compressed(staged, **arrays)
        os.link(staged, file)
    return sha256(file)


def _episode(env, _camera, job):
    case, row, recording = job
    scene = case["layout"]
    panda.reset(env, scene)
    return _render(env, scene["targets"], {**row, "layout_split": case["split"]}, recording)


def _libero_episode(job):
    task, assets, hz, case, identity, expected, recording = job
    archive = local_file(recording.source, recording.key + ".npz")
    env, row = vla_libero.replay(task, assets, hz, case, identity, archive, expected)
    return _render(env, None, row, recording)


def _libero_trials(jobs, workers):
    # Unlike the package bench, each layout uses its own mesh or fixture.
    if workers == 1:
        yield from map(_libero_episode, jobs)
        return
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    with ProcessPoolExecutor(min(len(jobs), workers), mp_context=get_context("spawn")) as pool:
        yield from pool.map(_libero_episode, jobs)


def _view_start(frame):
    return digest(b"".join(frame[k].tobytes() for k in sorted(frame))).hexdigest()


def _render(env, targets, row, recording):
    source, path, key, size, views, expected = recording
    data = vla._archive(source, ".", key, row["sha256"])
    rig = PandaRig(env, targets, size, views)
    # Use the already verified state at every observation, including the
    # terminal one. This rendering pass never interpolates or replans.
    fields = ("q", "v", "object", "rotation")
    if "body_position" in data:
        fields += ("body_position", "body_rotation")
    if "fixture_q" in data:
        fields += ("fixture_q",)
    frames = [rig.capture({k: data[k][t] for k in fields}) for t in range(panda.STEPS + 1)]
    streams = {k: np.stack([frame[k] for frame in frames]) for k in frames[0]}
    for i, view in enumerate(views):
        if view == panda_views(size)[0]:
            for k, source_key in (("rgb", "rgb"), ("depth_m", "depth"), ("instance", "instance")):
                if not np.array_equal(streams[k][:, i], data[source_key]):
                    raise ValueError(f"{key} front {k} differs from recorded observation")
    start = _view_start(frames[0])
    trajectory = {k: data[k] for k in ("time", "action", *vla.PROPRIO)}
    trajectory["rgb"] = streams.pop("rgb")
    return key, {
        **row,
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


def _process(source, path, views, workers, previous, asset):
    source, path = Path(source), Path(path)
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive worker count")
    if previous is None and path.exists():
        raise FileExistsError(f"Choose a fresh export directory: {path}")
    raw = local_file(source, "manifest.json").read_bytes()
    source_hash = digest(raw).hexdigest()
    if previous is not None and previous["source_sha256"] != source_hash:
        raise ValueError("Source manifest changed")
    src = json.loads(raw)
    cfg = src["config"]
    libero = cfg.get("schema") in vla_libero.SCHEMAS
    if "camera" not in cfg or not (libero or cfg.get("schema") == panda.SCHEMA):
        raise ValueError("Expected a native Panda collection with calibrated cameras")
    if asset is not None and not libero:
        raise ValueError("Only mug and drawer collections use --asset")
    size = cfg["camera"]["size"]
    views = panda_views(size) if views is None else tuple(views)
    if not views or len(set(v.name for v in views)) != len(views):
        raise ValueError("Provide at least one view and unique names")
    # The Panda articulation is shared by all three tasks. Reject bad
    # attachment frames before any replay, file creation or worker startup.
    parents = panda._robot(None, panda.PHYSICS_HZ[0] // panda.CONTROL_HZ).articulation.body_names
    for view in views:
        if view.parent != "world" and view.parent not in parents:
            raise ValueError(f"Unknown Panda camera parent {view.parent!r}")
    if libero:
        schedule, files, planned = vla_libero.prepare(src, asset)
    else:
        cases = {c["id"]: c for c in cfg["cases"]}
        counts = Counter(c["split"] for c in cases.values())
        schedule = {
            "seed": cfg["cases"][0]["seed"],
            "revision": cfg.get("scene_revision", 1),
            "layouts": {k: counts[k] for k in ("train", "development", "test")},
            "reserved_goal": cfg.get("reserved_goal"),
        }
        panda.audit(source, replay=True, workers=workers)
    doc = {
        "format": vla.FORMAT,
        "source_sha256": source_hash,
        "contract": vla._contract(schedule),
        "schedule": schedule,
        "size": size,
        "cameras": [v.description(size) for v in views],
    }
    if previous is None:
        path.mkdir(parents=True, exist_ok=False)
        for folder in ("trajectories", "evaluation"):
            (path / folder).mkdir()
    jobs = []
    for key, row in src["episodes"].items():
        expected = previous["episodes"][key] if previous is not None else None
        recording = _Recording(source, path, key, size, views, expected)
        if libero:
            jobs.append((schedule["task"], files, cfg["physics_hz"], *planned[key], row, recording))
        else:
            jobs.append((cases[row["case"]], row, recording))
    if libero:
        doc["episodes"] = dict(_libero_trials(jobs, workers))
        vla_libero.check_assets(cfg, asset)
    else:
        doc["episodes"] = dict(
            panda.rendered_trials(
                _episode,
                jobs,
                size,
                schedule["revision"],
                workers,
                pad_model=cfg.get("pad_compliance"),
                substeps=cfg["substeps"],
                workcell=cfg.get("workcell"),
                rotation_method=cfg.get("rotation_method", "frozen"),
            )
        )
    if sha256(source / "manifest.json") != source_hash:
        raise ValueError("Source changed during replay")
    vla._check_schedule(doc)
    if previous is None:
        # A partially rendered directory is never presented as a dataset.
        panda.atomic_json(path / "manifest.json", doc)
    elif json.loads(json.dumps(doc)) != previous:
        raise ValueError("Export metadata differs from source and replay")
    return vla.summary(doc)


def export(source, path, *, views=None, workers=1, asset=None):
    """Replay a complete source collection and export all attempts with a fixed rig."""
    return _process(source, path, views, workers, None, asset)


def audit(source, path, *, workers=1, asset=None):
    """Check every output channel against replay, including recalculated wrist poses."""
    doc = vla.manifest(path)
    return _process(source, path, vla._views(doc), workers, doc, asset)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario vla", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    coverage = sub.add_parser("coverage", help="Measure camera visibility on training movements")
    coverage.add_argument("dataset", type=Path)
    coverage.add_argument("--min-pixels", type=int, default=8)
    diversity = sub.add_parser(
        "diversity", help="Compare measured paths on matched training starts"
    )
    diversity.add_argument("dataset", type=Path)
    contrasts = sub.add_parser(
        "contrasts", help="Check successful sort trajectories against alternative instructions"
    )
    contrasts.add_argument("dataset", type=Path)
    mix = sub.add_parser("mix", help="Check combined training membership, calibration and files")
    mix.add_argument("datasets", type=Path, nargs="+")
    mix.add_argument("--views", nargs="+", help="Camera names in input order")
    paths = sub.add_parser("audit-paths", help="Re-simulate a Python-generated VLA path dataset")
    paths.add_argument("dataset", type=Path)
    paths.add_argument(
        "--asset", type=Path, help="Local turbosquid_objects directory or white_cabinet.xml"
    )
    paths.add_argument("--workers", type=int, default=1)
    for name, help_text in (
        ("export", "Replay Panda trials and write synchronized camera and action data"),
        ("audit", "Replay the source and regenerate all views for comparison"),
        ("replay-policy", "Re-simulate a policy run and check every channel and outcome"),
    ):
        child = sub.add_parser(name, help=help_text)
        child.add_argument(
            "source",
            type=Path,
            nargs="?" if name == "replay-policy" else None,
            help="Panda package, mug or drawer collection. Omit for Python path runs.",
        )
        child.add_argument(
            "--asset", type=Path, help="Original turbosquid_objects directory or white_cabinet.xml"
        )
        child.add_argument("dataset", type=Path, help="VLA dataset directory")
        child.add_argument(
            "--workers", type=int, default=1, help="CPU replay and rendering workers"
        )
        if name == "export":
            child.add_argument("--rig", type=Path, help="JSON list of camera mounts in view order")
        if name == "replay-policy":
            child.add_argument("run", type=Path, help="Completed rollout directory")
    args = parser.parse_args(argv)
    try:
        if args.command == "coverage":
            result = vla.coverage(args.dataset, min_pixels=args.min_pixels)
        elif args.command == "diversity":
            result = vla.path_diversity(args.dataset)
        elif args.command == "contrasts":
            from .panda_sort import contrasts as check_contrasts

            result = check_contrasts(args.dataset)
        elif args.command == "audit-paths":
            from .panda_paths import audit_paths

            result = audit_paths(args.dataset, workers=args.workers, asset=args.asset)
        elif args.command == "mix":
            dataset = vla.TrainingSet(args.datasets, views=args.views)
            for _ in dataset:
                pass  # Read and verify every selected trajectory without retaining it.
            result = dataset.summary()
        elif args.command == "export":
            views = None
            if args.rig is not None:
                views = [View(**item) for item in json.loads(args.rig.read_text())]
            result = export(
                args.source, args.dataset, views=views, workers=args.workers, asset=args.asset
            )
        elif args.command == "replay-policy":
            from .panda_rollout import replay

            result = replay(
                args.source, args.dataset, args.run, workers=args.workers, asset=args.asset
            )
        else:
            result = audit(args.source, args.dataset, workers=args.workers, asset=args.asset)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0
