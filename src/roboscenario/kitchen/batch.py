"""Freeze layout and goal splits before running resumable, independently replayed trials."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

from .. import HOME
from .cameras import covered
from .station import CHOICES, ITEM, SINGLE_TASKS, TARGETS, food_goals
from .trials import collect, replay


def plan(
    first_seed,
    train,
    validation,
    test,
    *,
    paired=False,
    home_only=False,
    ingredients=None,
    board=False,
    bare=False,
    mobile=False,
    shuttle=False,
    stacked=False,
    storage=None,
    refrigerated=False,
    shelf=None,
):
    counts = (train, validation, test)
    if (
        any(type(x) is not int or x < 0 for x in counts)
        or not sum(counts)
        or type(first_seed) is not int
        or not 0 <= first_seed <= 2**32 - sum(counts)
    ):
        raise ValueError("Choose nonnegative layout counts, at least one start and uint32 seeds")
    if type(home_only) is not bool:
        raise ValueError("Expected a boolean Home kitchen split flag")
    # Preserve train-only v2 plans byte for byte. New evaluation starts stay in Home.
    home_only = home_only or bool(validation or test)
    rows = []
    seed = first_seed
    if storage is not None and (not ingredients or bare or board or mobile or shuttle or stacked):
        raise ValueError("Choose --storage with a pair of groceries")
    if type(stacked) is not bool or (
        stacked and (bare or board or mobile or shuttle or not ingredients)
    ):
        raise ValueError("Use --stacked with the lower and upper pantry items")
    if type(shuttle) is not bool or (shuttle and (bare or board or mobile or not ingredients)):
        raise ValueError("Use --shuttle with a counter item and island item")
    if type(mobile) is not bool or (mobile and (bare or board or not ingredients)):
        raise ValueError("Island deliveries require ingredients without board or counter options")
    if type(bare) is not bool or (bare and (board or not ingredients)):
        raise ValueError("Open counter requires items and no board")
    if type(board) is not bool or (board and not ingredients):
        raise ValueError("Board requires ingredients")
    if type(refrigerated) is not bool or (refrigerated and (ingredients is not None or paired)):
        raise ValueError("Use the Home refrigerator setup by itself")
    if shelf is not None and (not refrigerated or not isinstance(shelf, str)):
        raise ValueError("Choose a shelf only with --fridge")
    if refrigerated:
        from .fridge import goals

        controls = [(key, "teacher") for key in goals("groceries" if shelf is None else shelf)]
    elif ingredients is not None:
        if paired:
            raise ValueError("Ingredients require a Home-only batch without --paired")
        if storage is not None:
            from .storage import goals

            tasks = goals(storage, ingredients)
        elif stacked:
            from .pantry import goals

            tasks = goals(ingredients)
        elif shuttle:
            from .shuttle import goals

            tasks = goals(ingredients)
        else:
            tasks = food_goals(ingredients, board=board, bare=bare, mobile=mobile)
        controls = [(task, "teacher") for task in tasks]
        ingredients = list(ingredients)
    elif paired:
        controls = [(task, "teacher") for task in CHOICES] + [
            ("cups_hold", "teacher"),
            ("lift_mug", "weak"),
        ]
    else:
        controls = [(task, "teacher") for task in SINGLE_TASKS] + [("lift", "weak")]
    for split, count in zip(("train", "validation", "test"), counts, strict=True):
        for _ in range(count):
            for task, controller in controls:
                rows.append(
                    dict(
                        split=split,
                        room=HOME,
                        seed=seed,
                        task=task,
                        **(dict(ingredients=ingredients) if ingredients else {}),
                        item=TARGETS.get(task, (ITEM, None))[0],
                        controller=controller,
                        reserved=split == "test",
                    )
                )
            seed += 1
    return dict(
        format="roboscenario.kitchen-plan/2",
        **({"home_only": True} if home_only else {}),
        **({"paired": True} if paired else {}),
        **({"refrigerated": True, "stocked": True} if refrigerated else {}),
        **({"shelf": shelf} if shelf and shelf != "groceries" else {}),
        **({"storage": storage} if storage else {}),
        **({"stacked": True} if stacked else {}),
        **({"shuttle": True} if shuttle else {}),
        **({"mobile": True} if mobile else {}),
        **({"bare": True} if bare else {}),
        **({"board": True} if board else {}),
        **(dict(ingredients=ingredients) if ingredients else {}),
        first_seed=first_seed,
        train=train,
        validation=validation,
        test=test,
        attempts=rows,
    )


def validate_plan(spec):
    """Rebuild bounded v2 plans, including the original single-mug format."""
    keys = ("first_seed", "train", "validation", "test")
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("attempts"), list)
        or any(type(spec.get(k)) is not int for k in keys)
        or sum(spec[k] for k in keys[1:]) > len(spec["attempts"])
        or type(spec.get("paired", False)) is not bool
    ):
        raise ValueError("Invalid kitchen split plan")
    expected = plan(
        **{k: spec[k] for k in keys},
        paired=spec.get("paired", False),
        home_only=spec.get("home_only", False),
        board=spec.get("board", False),
        bare=spec.get("bare", False),
        mobile=spec.get("mobile", False),
        shuttle=spec.get("shuttle", False),
        storage=spec.get("storage"),
        stacked=spec.get("stacked", False),
        refrigerated=spec.get("refrigerated", False),
        ingredients=spec.get("ingredients"),
        shelf=spec.get("shelf"),
    )
    if "home_only" not in spec and (spec["validation"] or spec["test"]):
        # Accept historical mixed-room manifests for reading, never for new collection.
        if spec.get("ingredients") is not None or spec.get("refrigerated"):
            raise ValueError("Invalid legacy kitchen split plan")
        expected.pop("home_only")
        for row in expected["attempts"]:
            row["room"] = {"train": HOME, "validation": "galley_kitchen", "test": "corner_kitchen"}[
                row["split"]
            ]
    if (
        spec != expected
        and expected.get("refrigerated")
        and "stocked" not in spec
        and "shelf" not in spec
    ):
        # Historic v2 batches had one carton and exactly two destinations.
        expected.pop("stocked")
        expected["attempts"] = [r for r in expected["attempts"] if r["item"] == "milk_carton"]
    if spec != expected:
        raise ValueError("Invalid kitchen split plan")


def name(row):
    return "{room}-{seed}-{task}-{controller}".format(**row)


def _read(path):
    return json.loads(path.read_bytes())


def _verify(folder, row):
    from ..sensor_capture import audit

    source = folder / "source"
    sensors = folder / "sensors"
    info = _read(source / "manifest.json")
    if any(info[key] != row[key] for key in ("seed", "room", "task", "item", "controller")):
        raise ValueError("Wrong trial at planned location")
    if info.get("ingredients") != row.get("ingredients"):
        raise ValueError("Wrong kitchen ingredients")
    if row["controller"] == "teacher" and info["outcome"]["passed"]:
        audit(source, sensors)
        (trial,) = _read(sensors / "manifest.json")["trials"]
        if not covered(trial, row["item"], info.get("items", [])):
            raise ValueError("Missing target or initial object visibility")
        pairs = len(trial["frames"]) - 1
        group = trial["start_group"]
        reset = trial["frames"][0]["observation_sha256"]
    else:
        replay(source)
        pairs = 0
        group = reset = None
    initial = sha256(json.dumps(info["initial"], sort_keys=True).encode()).hexdigest()
    return dict(
        **row,
        outcome=info["outcome"],
        start=initial,
        group=group,
        reset=reset,
        pairs=pairs,
        sha256=info["sha256"],
    )


def _attempt(job):
    root, row = job
    folder = root / name(row)
    try:
        if folder.exists():
            return _verify(folder, row)
        # Keep interrupted attempts outside the accepted set for diagnosis.
        path = Path(mkdtemp(dir=root, prefix=".trial-" + name(row) + "-"))
        spec = {key: row[key] for key in ("seed", "room", "task", "controller")}
        collect(
            path / "source", ingredients=row.get("ingredients"), sensors=path / "sensors", **spec
        )
        result = _verify(path, row)
        path.rename(folder)
        return result
    except Exception as exc:
        # Keep simulator and integrity errors distinct from completed physical failures.
        return dict(**row, error=f"{type(exc).__name__}: {exc}")


def _check_groups(rows):
    seen = {}
    matched = {}
    views = {}
    for row in rows:
        if "error" in row:
            continue
        key = (row["room"], row["seed"])
        if matched.setdefault(key, row["start"]) != row["start"]:
            raise ValueError("Commands did not use the same physical start")
        if row.get("reset") and views.setdefault(key, (row["group"], row["reset"])) != (
            row["group"],
            row["reset"],
        ):
            raise ValueError("Different initial observations for matched instructions")
        for key in ("start", "group"):
            value = row.get(key)
            if value and seen.setdefault(value, row["split"]) != row["split"]:
                raise ValueError("Matched kitchen start across splits")


def run(root, protocol, workers):
    validate_plan(protocol)
    if any(job["room"] != HOME for job in protocol["attempts"]):
        raise ValueError("Archived multi-room plans are read-only")
    root = Path(root)
    if workers < 1:
        raise ValueError("Choose at least one worker")
    root.mkdir(parents=True, exist_ok=True)
    spec = root / "plan.json"
    if spec.exists():
        if _read(spec) != protocol:
            raise ValueError("Choose a fresh directory for a changed kitchen plan")
    else:
        if any(root.iterdir()):
            raise ValueError("Choose an empty or matching kitchen directory")
        spec.write_text(json.dumps(protocol, indent=2) + "\n")
    (root / ".collection-paused").unlink(missing_ok=True)
    rows = []
    jobs = ((root, row) for row in protocol["attempts"])
    with ProcessPoolExecutor(workers) as pool:
        for row in pool.map(_attempt, jobs):
            rows.append(row)
            print(name(row), row.get("error") or row["outcome"]["failure"] or "pass", flush=True)
    _check_groups(rows)
    report = dict(
        attempts=rows,
        errors=sum("error" in r for r in rows),
        examples=sum(bool(r.get("pairs")) for r in rows),
        pairs=sum(r.get("pairs", 0) for r in rows),
    )
    temp = root / "index.tmp"
    temp.write_text(json.dumps(report, indent=2) + "\n")
    os.replace(temp, root / "index.json")
    if report["errors"]:
        raise ValueError(f"Inspect {report['errors']} errors in {root}/index.json before export")
    return {k: v for k, v in report.items() if k != "attempts"}
