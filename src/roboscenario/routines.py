"""Order independently validated Mobile Panda episodes into household routines."""

import argparse
import json
import re
import sys
from pathlib import Path

from . import tasks, workspace_runs
from .room_rgbd_capture import sha256
from .runtime import pickup_runtime

# These are separate reset scenarios. A transition describes what the
# operator must stage between them, never an unobserved robot action.
ROUTINES = {
    "make_coffee": (
        ("position_espresso_cup", 3402, "Empty demitasse on the counter"),
        ("brew_espresso", 3402, "Demitasse under both outlets"),
        ("retrieve_espresso", 3402, "Metered shot on the tray"),
    ),
    "prepare_breakfast": (
        ("retrieve_bottle", 2900, "Bottle on the refrigerator shelf"),
        ("fill_cup", 3402, "Cup beneath the faucet"),
        ("load_microwave", 3501, "Ramekin on the counter"),
        ("start_microwave", 3402, "Ramekin on the turntable"),
        ("unload_microwave", 3903, "Heating finished and the ramekin safe to move"),
    ),
    "clean_after_dinner": (
        ("clear_two_mugs", 3102, "Two mugs to clear"),
        ("rinse_plate", 3402, "Plate in the sink"),
        ("load_dishwasher", 3401, "Rinsed plate in its counter stand"),
        ("start_dishwasher", 3402, "Plate loaded and racks retracted"),
    ),
}


# A continuous routine is a single scored rollout with no reset between goals.
CONTINUOUS = {
    "prepare_breakfast": (
        (
            "prepare_breakfast",
            3501,
            "Bottle in the refrigerator, cup under the tap and ramekin on the counter",
        ),
    ),
    "clean_after_dinner": (
        (
            "clean_after_dinner",
            3401,
            "Plate under the faucet, two mugs on the ledges and empty lower rack",
        ),
    ),
    "make_coffee": (("make_coffee", 3402, "Empty demitasse on the counter"),),
}


def _recorded_setup(row):
    """Check an archived room against its own recipe, without regenerating it."""
    design = row.get("design")
    recipe = design.get("recipe") if isinstance(design, dict) else None
    if not isinstance(recipe, dict):
        return False
    finishes = recipe.get("finishes")
    return (
        bool(row.get("object") and row.get("scene"))
        and recipe.get("robot") == "mobile_panda"
        and recipe.get("template") == row["scene"]
        and isinstance(finishes, dict)
        and bool(finishes)
        and all(design.get(k) == v for k, v in finishes.items())
    )


def select(rows, action, seed, revision, *, archived=False):
    """Collection requires today's exact setup. Only playback can use a saved recipe."""
    expected = None if archived else tasks.shuffle(seed, action)
    return next(
        (
            r
            for r in rows
            if r.get("task") == action
            and r.get("seed") == seed
            and r.get("vla")
            and r.get("passed")
            and r.get("covered")
            and ((r.get("runtime") or {}).get("roboassets") or {}).get("commit") == revision
            and (
                _recorded_setup(r)
                if archived
                else all(r.get(field) == expected[field] for field in ("object", "design", "scene"))
            )
        ),
        None,
    )


def available(rows, revision, *, archived=False):
    """Link complete sets in the read-only gallery without starting collection."""
    result = {}
    for name, stages in ROUTINES.items():
        sequence = []
        for action, seed, setup in stages:
            row = select(rows, action, seed, revision, archived=archived)
            if row is None:
                break
            sequence.append(dict(id=row["id"], seed=seed, task=action, setup=setup))
        else:
            result[name] = sequence

    for name, ((action, preferred, setup),) in CONTINUOUS.items():
        # History is newest first. Keep one passing episode per exact layout
        # and seed. Each choice is a whole run, never an additional stage.
        choices = {}
        for row in rows:
            seed = row.get("seed")
            if (
                row.get("task") != action
                or type(seed) is not int
                or not 0 <= seed < 2**32
                or seed in choices
            ):
                continue
            if select((row,), action, seed, revision, archived=archived):
                choices[seed] = dict(id=row["id"], seed=seed, scene=row["scene"])
        if choices:
            selected = choices.get(preferred) or next(iter(choices.values()))
            stage = dict(id=selected["id"], seed=selected["seed"], task=action, setup=setup)
            if len(choices) > 1:
                stage["kitchens"] = sorted(choices.values(), key=lambda r: (r["scene"], r["seed"]))
            result[name + "_continuous"] = [stage]
    return result


def gallery(rows, revision, *, assets=None, trial=None):
    """Prefer current setups, preserving earlier recipes for read-only playback."""
    # The task sampler can change even when the asset dependency stays fixed.
    # Do not combine stages with and without named produce on the same release.
    actions = {
        action for stages in ROUTINES.values() for action, _, _ in stages
    } | CONTINUOUS.keys()
    grouped = {}
    order = {}
    for i, row in enumerate(rows):
        commit = ((row.get("runtime") or {}).get("roboassets") or {}).get("commit")
        seed, action = row.get("seed"), row.get("task")
        if (
            (assets and commit != assets)
            or not isinstance(commit, str)
            or not re.fullmatch("[0-9a-f]{40}", commit)
            or action not in actions
            or type(seed) is not int
            or not 0 <= seed < 2**32
            or not (row.get("passed") and row.get("vla") and row.get("covered"))
            or not _recorded_setup(row)
        ):
            continue
        current = commit == revision and select((row,), action, seed, commit) is not None
        sampled = "produce" in row["design"]["recipe"]
        grouped.setdefault((commit, current, sampled), []).append(row)
        order[row["id"]] = i
    best = {}
    for (commit, current, _), episodes in grouped.items():
        if trial:
            # A saved link keeps its exact recording, even after a retry on
            # the same seed. All other seeds retain newest-first ordering.
            episodes.sort(key=lambda r: r["id"] != trial)
            if episodes[0]["id"] != trial:
                continue
        for name, stages in available(episodes, commit, archived=True).items():
            # A recent capture of an unrelated task must not promote an
            # older recording of this routine above a more recent one.
            rank = -1 if current else min(order[s["id"]] for s in stages)
            if name not in best or rank < best[name][0]:
                best[name] = rank, (commit, current), stages
    sections = {}
    for name, (_, group, stages) in sorted(best.items(), key=lambda item: item[1][0]):
        sections.setdefault(group, {})[name] = stages
    return [
        dict(revision=commit, current=current, routines=choices)
        for (commit, current), choices in sections.items()
    ]


def stage(folder, row, setup):
    root = folder / "episodes" / row["id"]
    for name, field in (("manifest.json", "capture_sha256"), ("replay.json", "replay_sha256")):
        if sha256(root / name) != row[field]:
            raise ValueError(f"Changed recording {row['id']} / {name}")
    manifest = json.loads((root / "manifest.json").read_bytes())
    if sha256(root / "source/manifest.json") != manifest["source_sha256"]:
        raise ValueError("Changed source manifest")
    source = json.loads((root / "source/manifest.json").read_bytes())
    if source.get("runtime") != row["runtime"] or any(
        source["spec"].get(key) != row[key] for key in ("task", "seed", "object", "design", "scene")
    ):
        raise ValueError("Recording source or version mismatch")
    trial = manifest["trials"][0]
    outcome = trial["outcome"]
    if not outcome["passed"] or trial["instruction"] != row["instruction"]:
        raise ValueError("Recording outcome mismatch")
    return dict(
        setup=setup,
        episode=row["id"],
        task=row["task"],
        seed=row["seed"],
        scene=row["scene"],
        instruction=row["instruction"],
        steps=row["task_steps"],
        control_ticks=row["steps"],
        observation_action_pairs=len(trial["frames"]) - 1,
        replay_url=f"/?trial={row['id']}&seed={row['seed']}&mode=demo&tick=0",
        capture_sha256=row["capture_sha256"],
        replay_sha256=row["replay_sha256"],
        effects=outcome.get("effects", {}),
        **workspace_runs.step_metadata(outcome),
        **(
            dict(
                route=outcome["route"],
                base_travel_m=row["base_travel_m"],
            )
            if "route" in outcome
            else {}
        ),
    )


def recorded_stages(folder, report):
    """Resolve a completed report in its original order, even after the sampler changes."""
    kind = report.get("format") if isinstance(report, dict) else None
    if kind == "roboscenario.household/1":
        entries = report.get("episodes")
        if (
            report.get("missing") != []
            or not isinstance(entries, list)
            or report.get("ready") != len(entries)
            or report.get("requested") != len(entries)
        ):
            raise ValueError("Incomplete household report")
    elif kind == "roboscenario.routine/1":
        entries = report.get("stages")
    else:
        raise ValueError("Expected a RoboScenario household or routine report")

    revision = report.get("assets_revision")
    if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Missing RoboAssets commit in routine report")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Empty routine report")
    seen = set()
    for entry in entries:
        uid = entry.get("episode") if isinstance(entry, dict) else None
        if not isinstance(uid, str) or uid in seen:
            raise ValueError("Missing or duplicate trial in routine report")
        seen.add(uid)
        row = workspace_runs.summary(folder, uid)
        assets = (row.get("runtime") or {}).get("roboassets") or {}
        if not row["vla"] or assets.get("commit") != revision:
            raise ValueError(f"Ineligible recording or wrong RoboAssets release for {uid}")
        saved = stage(folder, row, entry.get("setup"))
        for key, value in saved.items():
            if key == "replay_url":
                continue
            if entry.get(key) != value:
                raise ValueError(f"Routine report mismatch for {uid} / {key}")
    if kind == "roboscenario.routine/1" and report.get("total_steps") != sum(
        len(entry["steps"]) for entry in entries
    ):
        raise ValueError("Incomplete routine report")
    return entries


def _episode(folder, rows, revision, action, seed, setup, collect_missing):
    row = select(rows, action, seed, revision)
    reused = row is not None
    if row is None and collect_missing:
        uid = tasks.record(folder, seed, demo=True, action=action)
        row = select([workspace_runs.summary(folder, uid)], action, seed, revision)
    if row is None:
        if not collect_missing:
            return None
        raise ValueError(f"New {action} seed {seed} failed the checks for {revision[:8]}")
    result = stage(folder, row, setup)
    if collect_missing and reused:
        workspace_runs.ensure_kitchen_demo(folder, row["id"])
    return result


def _household_plan():
    alternatives = {
        "prepare_breakfast": (3503, 3403, 3401, 3406),
        "clean_after_dinner": (3407, 3403, 3404, 3406, 3400),
        "make_coffee": (3403, 3406, 3407, 3408, 3409),
    }
    for name, ((action, preferred, setup),) in CONTINUOUS.items():
        for seed in (preferred, *alternatives[name]):
            yield "continuous", action, seed, setup
    for stages in ROUTINES.values():
        for action, seed, setup in stages:
            yield "stage", action, seed, setup
    for action, _, setup in ROUTINES["make_coffee"]:
        yield "stage", action, 3406, setup
    yield "appliance", "heat_breakfast", 3501, "Ramekin on the counter"
    for seed in (3401, 3404):
        yield "appliance", "load_and_start_dishwasher", seed, "Plate in the counter stand"
    yield "appliance", "wash_dinner_plate", 3401, "Plate in the counter stand"


def household(folder, revision, *, collect_missing=False):
    """Check the same tasks across releases without conflating their episode boundaries."""
    rows = workspace_runs.history(folder)
    plan = list(_household_plan())
    episodes, missing = [], []
    for index, (kind, action, seed, setup) in enumerate(plan, 1):
        if collect_missing:
            print(f"[{index}/{len(plan)}] {action} seed {seed}", file=sys.stderr, flush=True)
        item = _episode(folder, rows, revision, action, seed, setup, collect_missing)
        if item is None:
            missing.append(
                dict(kind=kind, task=action, seed=seed, scene=tasks.shuffle(seed, action)["scene"])
            )
            continue
        demo = folder / "episodes" / item["episode"] / "demo/kitchen/manifest.json"
        episodes.append(dict(kind=kind, has_demo=demo.is_file(), **item))
    return dict(
        format="roboscenario.household/1",
        assets_revision=revision,
        requested=len(plan),
        ready=len(episodes),
        with_demo=sum(e["has_demo"] for e in episodes),
        missing=missing,
        episodes=episodes,
    )


def build(folder, name, revision, *, collect_missing=False, continuous=False, seed=None):
    if continuous and name not in CONTINUOUS:
        raise ValueError(f"No continuous recording task for {name}")
    plan = (CONTINUOUS if continuous else ROUTINES)[name]
    if seed is not None:
        if not continuous:
            raise ValueError("Use --continuous with --seed. Each staged task has its own seed.")
        ((action, _, setup),) = plan
        plan = ((action, seed, setup),)
    rows = workspace_runs.history(folder)
    stages = []
    for action, seed, setup in plan:
        item = _episode(folder, rows, revision, action, seed, setup, collect_missing)
        if item is None:
            raise ValueError(
                f"Missing passing {action} seed {seed} at {revision[:8]}. Check camera coverage or use --collect-missing."
            )
        stages.append(item)
    return dict(
        format="roboscenario.routine/1",
        routine=name,
        assets_revision=revision,
        reset_between_stages=not continuous,
        stages=stages,
        total_steps=sum(len(s["steps"]) for s in stages),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "name",
        choices=[*ROUTINES, "all"],
        help="Choose all to check every household recording and alternate kitchen",
    )
    parser.add_argument("--workspace", type=Path)
    parser.add_argument(
        "--continuous",
        action="store_true",
        help="Use one uninterrupted robot trajectory through every station",
    )
    parser.add_argument(
        "--seed", type=int, help="Choose an exact kitchen seed for a continuous routine"
    )
    parser.add_argument("--checkout", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--collect-missing",
        action="store_true",
        help="Record missing stages and render missing HD views from saved trajectories",
    )
    args = parser.parse_args(argv)
    default = (
        args.checkout / "runs/workspace"
        if args.checkout
        else Path.home() / ".local/share/roboscenario"
    )
    if args.output and args.output.exists():
        parser.error(f"Output already exists: {args.output}")
    try:
        revision = pickup_runtime()["roboassets"]["commit"]
        folder = (args.workspace or default).expanduser().resolve() / "pickups"
        if args.name == "all":
            if args.continuous or args.seed is not None:
                parser.error("Choose one named routine to use --continuous or --seed.")
            doc = household(folder, revision, collect_missing=args.collect_missing)
        else:
            doc = build(
                folder,
                args.name,
                revision,
                collect_missing=args.collect_missing,
                continuous=args.continuous,
                seed=args.seed,
            )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    result = json.dumps(doc, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x") as stream:
            print(result, file=stream)
    print(result)
    return 0
