"""Collect and verify straight-line robot approaches in furnished RoboAssets rooms."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

FORMAT = "roboscenario.mobile/1"


def _encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def _start(room):
    return [
        {
            "instance": p.name,
            "model": p.asset.name,
            "model_sha256": sha256(p.asset.dumps().encode()).hexdigest(),
            "center_m": list(p.center),
            "yaw_rad": p.yaw,
        }
        for p in room.places
    ]


def _lanes(room, robot, archive):
    from roboassets.robot_rooms import APPROACHES

    from .asset_inputs import environment_names
    from .asset_room import from_environment
    from .mobile import lanes

    names = environment_names(archive)
    found = False
    for name in APPROACHES:
        if name in names and (room is None or room == name):
            for lane in lanes(from_environment(name, archive=archive)):
                if robot is None or robot == lane.robot.name:
                    found = True
                    yield lane
    if not found:
        raise ValueError(f"No docking approach for room={room!r}, robot={robot!r}")


def _actors(lane):
    return {
        "room": lane.room.name,
        "robot": lane.robot.name,
        "dock": lane.dock.name,
        "cargo": [p.name for p in lane.cargo],
        "distance_m": lane.distance_m,
    }


def _record(*, room, robot, steps, goal, actions, archive):
    from .mobile import GOALS, TOLERANCE_M

    if (actions is None) != (goal is None):
        raise ValueError("Supply --actions and --goal together")
    if actions is not None and not (room and robot):
        raise ValueError("Choose --room and --robot for supplied actions")
    attempts, starts = [], {}
    for lane in _lanes(room, robot, archive):
        start = _start(lane.room)
        key = sha256(_encode(start)).hexdigest()
        starts[key] = start
        if actions is None:
            runs = [(g, "reference", lane.script(g, steps=steps)) for g in GOALS]
            # An independent docking attempt whose wheel travel is 5 cm short.
            short = lane.script("dock", steps=steps) * (1 - 0.05 / lane.distance_m)
            runs.append(("dock", "short", short))
        else:
            runs = [(goal, "supplied", actions)]
        for command, controller, controls in runs:
            attempts.append(
                {
                    **_actors(lane),
                    "start_sha256": key,
                    "controller": controller,
                    **lane.execute(command, controls),
                }
            )
    passed = sum(a["passed"] for a in attempts)
    data = _encode({"starts": starts, "attempts": attempts})
    manifest = {
        "format": FORMAT,
        "method": "straight_wheel_kinematics",
        "payload_motion": "fixed_relative_to_robot",
        "privileged_controller": True if actions is None else None,
        "tolerance_m": TOLERANCE_M,
        "source": "catalog" if archive is None else "archive",
        "room": room,
        "robot": robot,
        "goal": goal,
        "steps": len(attempts[0]["wheel_radians"]),
        "starts": len(starts),
        "passed": passed,
        "failed": len(attempts) - passed,
        "attempts_sha256": sha256(data).hexdigest(),
    }
    return manifest, data


def collect(path, *, room=None, robot=None, steps=80, goal=None, actions=None, archive=None):
    """Write complete trials once. Invalid setups and malformed actions raise before recording."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a fresh recording directory: {path}")
    manifest, data = _record(
        room=room, robot=robot, steps=steps, goal=goal, actions=actions, archive=archive
    )
    path.mkdir(parents=True, exist_ok=False)
    (path / "attempts.json").write_bytes(data)
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def replay(path, *, archive=None):
    """Rebuild the room, rerun every command and compare the full recording."""
    path = Path(path)
    info = json.loads((path / "manifest.json").read_bytes())
    data = (path / "attempts.json").read_bytes()
    if (
        not isinstance(info, dict)
        or info.get("format") != FORMAT
        or info.get("attempts_sha256") != sha256(data).hexdigest()
    ):
        raise ValueError("Unsupported mobile format or attempts hash mismatch")
    if (archive is None) != (info.get("source") == "catalog"):
        raise ValueError("Replay needs the original source. Supply --archive for an archive run")
    try:
        actions = None
        if info["goal"] is not None:
            actions = json.loads(data)["attempts"][0]["wheel_radians"]
        actual, generated = _record(
            room=info["room"],
            robot=info["robot"],
            steps=info["steps"],
            goal=info["goal"],
            actions=actions,
            archive=archive,
        )
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("Invalid mobile recording") from exc
    if _encode(info) != _encode(actual) or data != generated:
        raise ValueError("Replay mismatch in models, poses, actions or outcomes")
    return actual


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roboscenario mobile", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("list", help="Show validated straight approaches")
    run = sub.add_parser("collect", help="Record matched attempts or one supplied wheel sequence")
    check = sub.add_parser("replay", help="Verify a saved recording")
    for cmd in (show, run):
        cmd.add_argument("--room", help="RoboAssets environment ID")
        cmd.add_argument("--robot", help="Robot instance ID")
    for cmd in (run, check):
        cmd.add_argument("path", type=Path)
    for cmd in (show, run, check):
        cmd.add_argument("--archive", type=Path, help="Local RoboAssets environments.zip")
    controls = run.add_mutually_exclusive_group()
    controls.add_argument("--steps", type=int, default=80, help="Increments per scripted attempt")
    controls.add_argument("--actions", type=Path, help="JSON list of [left, right] wheel radians")
    run.add_argument("--goal", choices=("dock", "wait", "hold"), help="Goal for supplied actions")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            result = [_actors(lane) for lane in _lanes(args.room, args.robot, args.archive)]
        elif args.command == "collect":
            actions = json.loads(args.actions.read_bytes()) if args.actions else None
            if args.actions and actions is None:
                raise ValueError("Expected a JSON array of wheel increments")
            result = collect(
                args.path,
                room=args.room,
                robot=args.robot,
                steps=args.steps,
                goal=args.goal,
                actions=actions,
                archive=args.archive,
            )
        else:
            result = {**replay(args.path, archive=args.archive), "verified": True}
    except ImportError as exc:
        print(f"Install the room tools with pip install '.[assets]'. {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(f"roboscenario mobile: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0
