"""Audit the single-station counter recordings from their saved replays."""

import argparse
import json
from pathlib import Path

import numpy as np

from roboscenario.kitchen.activities import ACTIVITIES, BANQUET, CLEANING
from roboscenario.kitchen.diversity import validate_trio
from roboscenario.kitchen.jobs import JOBS
from roboscenario.kitchen.procedure_jobs import Procedure
from roboscenario.kitchen.sequence_jobs import Sequence
from roboscenario.lerobot_export import CAMERAS, DEPTH_LIMIT_M, DEPTH_MIN_M, HEIGHT, WIDTH
from roboscenario.tasks import task_steps

ACTIONS = (
    "unstack_plates",
    "separate_bowls",
    "rest_spoon",
    "sort_produce",
    "serve_coffee",
    *JOBS,
    *ACTIVITIES,
)


def shape(instance):
    """Ignore asset names, labels and finishes when checking for duplicate designs."""
    parts = instance["links"]["body"]
    return json.dumps([{k: p.get(k) for k in ("pose", "size", "bevel", "profile")} for p in parts])


def _check_meal(goal, local, fixtures):
    """Compare the actual final workpiece poses with the visible serving ware."""

    def target(i, name, offset=(0, 0), radius=0.014):
        if np.linalg.norm(local[i, :2] - fixtures[name][:2] - offset) > radius:
            raise ValueError("Food outside its assigned place")

    def layered(bottom, top):
        delta = local[top] - local[bottom]
        if np.linalg.norm(delta[:2]) > 0.012 or not 0.024 < delta[2] < 0.044:
            raise ValueError("Missing or off-center layer")

    if goal in ("slider_plate", "cookie_plate", "caprese_plate", "toast_plate"):
        target(0, "serving_plate")
        if goal == "toast_plate":
            target(1, "spreader_rest")
            layered(0, 2)
            if local[0, 0] - local[1, 0] < 0.1:
                raise ValueError("Spreader on wrong side")
        else:
            layered(0, 1)
            layered(1, 2)
    elif goal in ("open_roll_plates", "hash_plates"):
        other, topping = (1, 2) if goal == "open_roll_plates" else (2, 1)
        target(0, "plate_0")
        target(other, "plate_1")
        layered(0, topping)
        layered(other, 3)
        if local[other, 1] - local[0, 1] < 0.11:
            raise ValueError("Portions out of order")
    elif goal == "muffin_pan":
        for i in range(3):
            target(i, goal, (0, (i - 1) * 0.097), radius=0.010)
    elif goal == "muffin_rack":
        target(0, "cooling_rack", (0.045, -0.044))
        target(1, "cooling_rack", (-0.045, 0.044))
    elif goal == "bonbon_box":
        for i, (x, y) in enumerate(((1, -1), (-1, -1), (1, 1), (-1, 1))):
            target(i, goal, (x * 0.056, y * 0.052))
    elif goal == "fruit_tart":
        for i, offset in enumerate(((0, -0.058), (0.051, 0.036), (-0.051, 0.036))):
            target(i, goal, offset)
    elif goal == "drink_tray":
        for i in range(2):
            drink = fixtures[f"drink_{i}"]
            delta = abs(local[i, :2] - drink[:2])
            if delta[1] > 0.012 or not 0.101 < delta[0] < 0.13:
                raise ValueError("Cookie missing from its drink")
    elif goal == "covered_lunch":
        target(0, "lunch_box", (0, -0.042))
        target(1, "lunch_box", (0, 0.042))
        target(2, "lunch_box")
        height = local[:, 2] - fixtures["lunch_box"][2]
        if not np.allclose(height, (0.008, 0.008, 0.068), rtol=0, atol=0.002):
            raise ValueError("Lunch box is not closed")
    elif goal == "unpacked_lunch":
        target(1, "side_dish_0")
        target(2, "side_dish_1")
        if np.linalg.norm(local[0, :2] - fixtures["lunch_box"][:2]) < 0.195:
            raise ValueError("Lid overlaps lunch box")
    elif goal == "tasting_plates":
        for i in range(3):
            target(i, f"saucer_{i}")
        if not local[1, 1] < local[0, 1] < local[2, 1]:
            raise ValueError("Bun must be between the dumplings")
    else:
        step = 0.071 if goal == "shared_fruit_bowl" else 0.096
        lanes = {"taco_tray": (0, -1, 1), "ice_tub": (1, 0, -1), "shared_fruit_bowl": (1, 0, -1)}
        for i, lane in enumerate(lanes.get(goal, (-1, 0, 1))):
            target(i, goal, (0, step * lane))


def check_directions(replay, positions):
    """Check final placements from the parked robot looking along local -Y."""
    task = replay["task"]
    instances = {p["name"]: np.asarray(p["pose"]).reshape(3, 4) for p in replay["instances"]}
    frame = instances["mobile_panda"]
    local = (np.asarray(positions) - frame[:, 3]) @ frame[:, :3]
    activity = ACTIVITIES.get(task)
    if activity in BANQUET:
        from .banquet import check_service

        fixtures = {name: (p[:, 3] - frame[:, 3]) @ frame[:, :3] for name, p in instances.items()}
        check_service(activity, local, fixtures)
        return
    if isinstance(activity, (Sequence, Procedure)):
        fixtures = {name: (p[:, 3] - frame[:, 3]) @ frame[:, :3] for name, p in instances.items()}
        if isinstance(activity, Sequence):
            from .sequence_review import directions

            directions(activity, local, fixtures)
        elif activity.site == "range":
            from .range_service import verify_cooking

            verify_cooking(activity, local, fixtures)
        elif activity.site == "sink":
            from .sink_service import verify_service

            verify_service(activity, local, fixtures)
        else:
            raise ValueError("Unknown procedure")
        return
    if activity and activity.site in {"meal", "baking"} and not activity.between:
        fixtures = {
            name: (pose[:, 3] - frame[:, 3]) @ frame[:, :3] for name, pose in instances.items()
        }
        _check_meal(activity.goal, local, fixtures)
    if activity and activity.site == "range":
        center = instances["cooking_vessel"][:, 3]
        if task in {"stack_pancakes", "serve_mushroom_hash"} and (
            np.linalg.norm(local[1, :2] - local[0, :2]) > 0.012
            or not 0.025 < local[1, 2] - local[0, 2] < 0.042
        ):
            raise ValueError("The topping is not centered on the base")
        if not activity.between:
            before = np.array([instances[n][:, 3] for n in replay["outcome"]["workpieces"]])
            inside = np.linalg.norm((before - center)[:, :2], axis=1)
            after = np.linalg.norm((np.asarray(positions) - center)[:, :2], axis=1)
            if activity.goal in {
                "steam_basket",
                "saute_pan",
                "breakfast_griddle",
                "egg_pot",
                "bain_marie",
            }:
                if inside.min() < 0.20 or after.max() > 0.075 or local[1, 1] - local[0, 1] < 0.070:
                    raise ValueError("Pan not loaded in the correct order")
            elif inside.max() > 0.075 or after.min() < 0.20:
                raise ValueError("Both foods must leave the pan")
    if task in {"lay_spoon", "lay_napkin"}:
        reference = (instances["place_dish"][:, 3] - frame[:, 3]) @ frame[:, :3]
        right = reference[0] - local[0, 0]
        if (right if task == "lay_spoon" else -right) < 0.10:
            raise ValueError("Wrong side of place setting")
    if task in {"set_cutlery", "lay_soup_place", "set_lunch_place"}:
        dish = (instances["place_dish"][:, 3] - frame[:, 3]) @ frame[:, :3]
        if not local[0, 0] > dish[0] + 0.1 > dish[0] - 0.1 > local[1, 0]:
            raise ValueError("Expected objects on opposite sides of the diner's plate")
    if task in {"set_brunch", "dress_espresso", "assemble_condiments", "serve_pastry_selection"}:
        if min(local[0, 0] - local[1, 0], local[2, 0] - local[0, 0]) < 0.12:
            raise ValueError("Incorrect order across table")
    if task in {"serve_coffee", "pack_lunch", "pouring_set", "set_salt_pepper"}:
        if local[1, 1] - local[0, 1] < 0.08:
            raise ValueError("Expected the far position before the near one")
    if (
        task
        in {
            "order_tins",
            "tea_for_one",
            "clear_flatware",
            "clear_coffee",
            "serve_muffin",
            "serve_fruit_course",
            "serve_bread",
            "set_breakfast",
            "share_preserves",
        }
        and local[0, 0] - local[1, 0] < 0.08
    ):
        raise ValueError("Second object must be on the right")
    if task == "order_tins":

        def height(name):
            bottom, top = next(p["bounds"] for p in replay["instances"] if p["name"] == name)
            return top[2] - bottom[2]

        short, tall = replay["outcome"]["workpieces"]
        if height(short) >= height(tall):
            raise ValueError("Tins are out of height order")


def check(r):
    ticks = r["step_ticks"]
    outcome = r["outcome"]
    n = r["steps"]
    if (
        ticks != outcome["step_ticks"]
        or len(ticks) != len(task_steps(r["task"]))
        or list(task_steps(r["task"])) != r["task_steps"]
        or not all(a < b <= n for a, b in zip([0, *ticks], ticks))
    ):
        raise ValueError("Inconsistent step times or instructions")
    if not outcome["passed"] or not r["torso_locked"] or r["base_travel_m"] > 1e-6:
        raise ValueError("Unsuccessful or mobile trial")
    if not np.array_equal(r["frames"], np.arange(0, n + 1, 25)) or len(r["visibility"]) != len(
        r["frames"]
    ):
        raise ValueError("Policy and simulation clocks disagree")
    cmd = np.asarray(r["commands"])
    if cmd.shape != (n, 12) or not np.isfinite(cmd).all():
        raise ValueError("Corrupt commands")
    for joint in ("left_wheel", "right_wheel", "torso"):
        m = np.asarray(r["motion"]["mobile_panda." + joint])
        if not np.allclose(m, m[0], atol=1e-6, rtol=0):
            raise ValueError(f"Unexpected {joint} movement")
    targets = outcome["workpieces"]
    errors = outcome["errors_m"]
    if len(errors) != (len(targets) if r.get("destination") else 0) or not all(
        0 <= e < 0.012 for e in errors
    ):
        raise ValueError("Missing placement or off target")
    activity = ACTIVITIES.get(r["task"])
    transfers = None
    if isinstance(activity, Sequence):
        from .sequence_review import visits

        transfers = visits(activity, r)
    shapes = []
    positions = []
    start = 0
    for i, name in enumerate(targets):
        body = np.asarray(r["motion"][name + ".body"]).reshape(-1, 3, 4)
        z = body[:, 2, 3]
        if len(body) != n + 1 or not np.isfinite(body).all() or z.max() - z[0] < 0.08:
            raise ValueError(f"Incomplete lift of {name}")
        grasp = transfers[i]["grasp"] if transfers else outcome["events"]["grasp_" + name]
        processed = bool(activity and activity.between)
        if isinstance(activity, Procedure):
            processed = i in activity.processed
        end = start + 2 + (len(activity.between) if processed else 0)
        if not (0 < grasp <= ticks[start]) or (i and grasp <= ticks[start - 1]):
            raise ValueError(f"Out of order grasp of {name}")
        evidence = outcome["events"].get("process_" + name)
        if processed != (evidence is not None):
            raise ValueError("Unexpected or missing contact process")
        if processed:
            if evidence["ticks"] != ticks[start + 1 : end - 1]:
                raise ValueError("Process step times disagree")
            if activity in CLEANING or activity.site == "baking":
                from .surface_motion import verify_surface

                verify_surface(r, body[:, :, 3], evidence)
            if activity.site == "sink":
                from .washing import verify_dip

                verify_dip(r, body[:, :, 3], evidence)
            if activity.site == "range":
                from .hob_motion import verify_hob

                verify_hob(r, body[:, :, 3], evidence, visit=i, start=ticks[start])
        for camera in ("onboard", "wrist"):
            seen = [
                sample[camera][name]
                for t, sample in zip(r["frames"], r["visibility"], strict=True)
                if grasp - 250 <= t <= grasp
            ]
            if not seen or max(seen) == 0:
                raise ValueError(f"No {camera} view approaching {name}")
        positions.append(body[ticks[end - 1] if transfers else -1, :, 3])
        start = end
        final = body[-125:, :, 3]
        if np.linalg.norm(final - final[-1], axis=1).max() > 0.005:
            raise ValueError(f"Unstable final position of {name}")
        shapes.append(shape(next(p for p in r["instances"] if p["name"] == name)))
    check_directions(r, positions)
    return tuple(shapes)


def validate_counter(replays):
    """Additional checks for the locked-torso counter task collection."""
    shapes = [check(r) for r in replays]
    if not all(shapes) or any(len(set(parts)) != 3 for parts in zip(*shapes, strict=True)):
        raise ValueError("Missing or repeated workpiece geometry")


def check_depth(folder, replay):
    """Check the exporter limits, including the terminal observation."""
    files = sorted((folder / "observations").rglob("*.npz"))
    if not files or [int(path.stem) for path in files] != replay["frames"]:
        raise ValueError("Incomplete depth observations")
    for path in files:
        with np.load(path, allow_pickle=False) as observation:
            for camera in CAMERAS:
                depth = observation[camera + "_depth_m"]
                if depth.shape != (HEIGHT, WIDTH) or depth.dtype.kind != "f":
                    raise ValueError(f"Malformed {camera} depth in {path}")
                valid = (depth >= DEPTH_MIN_M) & (depth <= DEPTH_LIMIT_M)
                if not valid.all():
                    raise ValueError(f"{camera} depth outside LeRobot range in {path}")


def audit(gallery, actions, *, media=False):
    """Check the requested trios without rebuilding their recorded scenes."""
    if media:
        from .recording_review import check_recording

    groups = {key: [] for key in actions}
    for path in (gallery / "episodes").glob("*/summary.json"):
        row = json.loads(path.read_bytes())
        if row["task"] in groups:
            groups[row["task"]].append((row, path.parent))
    failures = []
    for key, rows in groups.items():
        try:
            replays = []
            for row, folder in rows:
                if media:
                    check_recording(folder, row)
                replay = json.loads((folder / "replay.json").read_bytes())
                check_depth(folder, replay)
                replays.append({**row, **replay})
            validate_trio(replays)
            validate_counter(replays)
        except (OSError, KeyError, IndexError, StopIteration, ValueError) as e:
            failures.append(f"{key} {e}")
        else:
            print(key, *(r["seed"] for r in replays), flush=True)
    if failures:
        raise ValueError("\n".join(failures))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gallery", type=Path)
    parser.add_argument("actions", nargs="*")
    parser.add_argument(
        "--activities",
        action="store_true",
        help="Check only the multi-step kitchen activity collection",
    )
    parser.add_argument(
        "--media",
        action="store_true",
        help="Verify source, motion, sensor, HD frame and video checksums",
    )
    args = parser.parse_args(argv)
    if args.activities and args.actions:
        parser.error("Choose --activities or individual task names")
    actions = ACTIVITIES if args.activities else args.actions or ACTIONS
    audit(args.gallery, actions, media=args.media)


if __name__ == "__main__":
    main()
