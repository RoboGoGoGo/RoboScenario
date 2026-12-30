"""Order independently validated Mobile Panda episodes into household routines."""

import argparse
import json
import re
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


def gallery(rows, revision):
    """Prefer the current release, then show any missing routines as archived."""
    # History is newest first. Group whole episodes before selecting, so even
    # the staged routines cannot combine kitchens from two releases.
    grouped = {}
    order = {}
    for i, row in enumerate(rows):
        commit = ((row.get("runtime") or {}).get("roboassets") or {}).get("commit")
        if isinstance(commit, str) and re.fullmatch("[0-9a-f]{40}", commit):
            grouped.setdefault(commit, []).append(row)
            order[row["id"]] = i
    best = {}
    for commit, episodes in grouped.items():
        for name, stages in available(episodes, commit, archived=commit != revision).items():
            # A recent capture of an unrelated task must not promote an
            # older recording of this routine above a more recent one.
            rank = -1 if commit == revision else min(order[s["id"]] for s in stages)
            if name not in best or rank < best[name][0]:
                best[name] = rank, commit, stages
    sections = {}
    for name, (_, commit, stages) in sorted(best.items(), key=lambda item: item[1][0]):
        sections.setdefault(commit, {})[name] = stages
    groups = [
        dict(revision=commit, current=commit == revision, routines=choices)
        for commit, choices in sections.items()
    ]
    return groups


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
        row = select(rows, action, seed, revision)
        reused = row is not None
        if row is None and collect_missing:
            uid = tasks.record(folder, seed, demo=True, action=action)
            row = select([workspace_runs.summary(folder, uid)], action, seed, revision)
        if row is None:
            raise ValueError(
                f"Missing passing {action} seed {seed} at {revision[:8]}. Check camera coverage or use --collect-missing."
            )
        stages.append(stage(folder, row, setup))
        if collect_missing and reused:
            workspace_runs.ensure_kitchen_demo(folder, row["id"])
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
    parser.add_argument("name", choices=ROUTINES)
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
        doc = build(
            (args.workspace or default).expanduser().resolve() / "pickups",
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
