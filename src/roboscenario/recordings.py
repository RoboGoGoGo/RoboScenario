"""Compare saved Mobile Panda kitchens with the installed release without recording."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode

from . import tasks, workspace_runs
from .kitchen.ingredients import overrides
from .runtime import pickup_runtime


def _comparison(row, revision):
    """Keep the task, target, seed and any explicitly selected ingredients or room."""
    uid = row["id"]
    design = row["design"]
    old = (row.get("runtime") or {}).get("roboassets") or {}
    commit = old.get("commit")
    if commit is not None and not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid RoboAssets revision")
    query = dict(trial=uid, seed=row["seed"], mode="policy", tick=0)
    if commit:
        query["assets"] = commit
    entry = dict(
        episode=uid,
        task=row["task"],
        object=row["object"],
        seed=row["seed"],
        recorded_scene=row["scene"],
        recorded_assets=commit,
        recorded_runtime=row.get("runtime"),
        vla=row["vla"],
        control_ticks=row["steps"],
        replay_url="/?" + urlencode(query),
    )
    if "extended_model" in design:
        entry["extended_model"] = design["extended_model"]
    if "repeat_of" in row:
        entry["repeat_of"] = row["repeat_of"]
    try:
        now = tasks.shuffle(row["seed"], row["task"], object_key=row["object"], **overrides(design))
    except (ValueError, KeyError) as exc:
        return dict(entry, status="unavailable", reason=str(exc))
    before, after = design.get("recipe", {}), now["design"]["recipe"]
    changes = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    fields = sorted(
        k for k in design.keys() | now["design"].keys() if design.get(k) != now["design"].get(k)
    )
    if fields or row["scene"] != now["scene"]:
        status = "changed_setup"
    elif not commit:
        status = "unversioned"
    else:
        status = "current" if commit == revision else "different_assets"
    return dict(
        entry,
        status=status,
        current_scene=now["scene"],
        changed_recipe_fields=changes,
        changed_design_fields=fields,
    )


def _checked_file(root, name, digest):
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError(f"Missing or invalid SHA-256 for {name}")
    try:
        return workspace_runs._file(root, name, digest)
    except ValueError as exc:
        raise ValueError(f"Missing or changed file {name}") from exc


def _checked_trial(root, row):
    """Check the source, capture, playback and trajectory before reading observations."""
    capture = json.loads(_checked_file(root, "manifest.json", row["capture_sha256"]).read_bytes())
    source = json.loads(
        _checked_file(root, "source/manifest.json", capture["source_sha256"]).read_bytes()
    )
    if (
        source["id"] != row["id"]
        or source.get("runtime") != row.get("runtime")
        or source.get("repeat_of") != row.get("repeat_of")
        or any(source["spec"][k] != row[k] for k in ("scene", "task", "seed", "design", "object"))
    ):
        raise ValueError("Summary and source disagree")
    _checked_file(root, "replay.json", row["replay_sha256"])
    (trial,) = capture["trials"]
    _checked_file(root, "trajectory/000.npz", trial["trajectory_sha256"])
    return trial


def _verify(root, row):
    """Follow the stored hashes from the summary through every captured frame."""
    trial = _checked_trial(root, row)
    frames = trial["frames"]
    seen = set()
    tick = -1
    for frame in frames:
        path = Path(frame["file"])
        if path.is_absolute() or ".." in path.parts or path.suffix != ".npz" or path in seen:
            raise ValueError("Expected distinct relative frame paths")
        if type(frame["tick"]) is not int or frame["tick"] <= tick:
            raise ValueError("Frame ticks must increase")
        tick = frame["tick"]
        seen.add(path)
        _checked_file(root, "observations" / path, frame["observation_sha256"])
        _checked_file(root, "evaluation" / path, frame["evaluation_sha256"])
    if not frames or frames[0]["tick"] != 0 or tick != row["steps"]:
        raise ValueError("Incomplete frame range")
    return len(frames)


def inventory(workspace, *, verify_files=False):
    folder = Path(workspace).resolve() / "pickups"
    installed = pickup_runtime()
    revision = installed["roboassets"]["commit"]
    entries, errors = [], []
    directory = folder / "episodes"
    if directory.is_symlink():
        raise ValueError("Unexpected link to an episode directory")
    for child in sorted(directory.iterdir()) if directory.exists() else ():
        uid = child.name
        if not re.fullmatch("[0-9a-f]{32}", uid):
            continue  # Ignore in-progress captures.
        try:
            row = workspace_runs.summary(folder, uid)
            if row.get("robot") != "mobile_panda" or row.get("method") != "joint_effort":
                continue
            entry = _comparison(row, revision)
            if verify_files:
                print(
                    f"Checking recording {len(entries) + len(errors) + 1} ({uid})",
                    file=sys.stderr,
                    flush=True,
                )
                entry["verified_frames"] = _verify(child, row)
            entries.append(entry)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(dict(episode=uid, reason=str(exc)))
    return dict(
        format="roboscenario.recordings/1",
        assets_revision=revision,
        runtime=installed,
        checked_files=verify_files,
        counts=dict(Counter(e["status"] for e in entries)),
        episodes=entries,
        errors=errors,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario recordings", description=__doc__)
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--output", type=Path, help="Write the comparison to a new JSON file")
    parser.add_argument(
        "--verify-files", action="store_true", help="Read and verify every saved sensor frame"
    )
    args = parser.parse_args(argv)
    parent = (
        args.checkout / "runs/workspace"
        if args.checkout
        else Path.home() / ".local/share/roboscenario"
    )
    workspace = (args.workspace or parent).expanduser().resolve()
    try:
        if args.output:
            if args.output.resolve().is_relative_to(workspace / "pickups/episodes"):
                parser.error("Choose an output outside the episode directory")
            if args.output.exists():
                parser.error(f"Output already exists: {args.output}")
        report = inventory(workspace, verify_files=args.verify_files)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x") as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                print(file=stream)
            print(
                f"{len(report['episodes'])} compared, {len(report['errors'])} with errors",
                file=sys.stderr,
            )
        else:
            print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return int(bool(report["errors"]))
