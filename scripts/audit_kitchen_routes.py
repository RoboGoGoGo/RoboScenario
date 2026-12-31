"""Check inter-appliance drives across sampled room sizes without recording or running a teacher."""

import argparse
import json
from itertools import product

import numpy as np

from roboscenario import runtime, tasks
from roboscenario.kitchen import route_checks, trials
from roboscenario.kitchen.appliance_jobs import ROUTES
from roboscenario.kitchen.outcomes import _clear
from roboscenario.kitchen.route import Crossing
from roboscenario.kitchen.station import build_station


def matrix(task):
    """Use the first natural seed for each supported template and size."""
    missing = set(product(tasks.kitchen_templates(task), tasks.kitchen_sizes(task)))
    for seed in range(3400, 13400):
        template, size, _ = tasks.draw_target(seed, task)
        if (template, size) in missing:
            missing.remove((template, size))
            yield seed
            if not missing:
                return
    raise ValueError(f"No representative seed found for {sorted(missing)}")


def samples(route, index, stride):
    """Integrate the wheel references, including both ends of every turn and straight leg."""
    _, crossing, origin = route.segments[index]
    base = route.segments[index - 1][1].arm.base
    drive = route.drive
    path = [crossing.start]
    start = crossing.approach
    for end, ticks, _ in crossing.moves:
        for tick in range(0, ticks, stride):
            u = min(tick + stride, ticks) / ticks
            at = start + (end - start) * u**3 * (10 - 15 * u + 6 * u * u)
            path.append(crossing._reference(at, 0)[0])
        start = end
    q = np.stack(path)
    q[:, :2] += origin
    # Wheels rotate in opposite directions during a turn. The zero-radius
    # turn assumption would give a wrong integral on an arc.
    wheels = np.diff(q[:, drive.wheels], axis=0) * drive.radius
    travel = wheels.mean(axis=1)
    angle = (wheels[:, 1] - wheels[:, 0]) / drive.track
    if np.any((abs(travel) > 1e-9) & (abs(angle) > 1e-9)):
        raise ValueError("Expected separate rotations and straight drives")
    frame = np.linalg.inv(route.arm.base.root) @ base.root
    start_xy = (frame @ [*drive.axle, 1])[:2] - drive.axle[:2]
    yaw = base.yaw - route.arm.base.yaw + np.r_[0, angle.cumsum()]
    x = start_xy[0] + np.r_[0, (travel * np.sin(yaw[:-1])).cumsum()]
    y = start_xy[1] - np.r_[0, (travel * np.cos(yaw[:-1])).cumsum()]
    return dict(q=q, odometry=np.column_stack((x, y, yaw)))


def inspect_route(route, stride):
    for i, (_, leg, _) in enumerate(route.segments):
        if not isinstance(leg, Crossing):
            continue
        planned = samples(route, i, stride)
        stop = route.segments[i + 1][1]
        offset, angle = route_checks._position_errors(
            route, stop.arm.base, planned["odometry"][-1:]
        )
        yield dict(
            destination=route.sequence[i // 2 + 1],
            samples=len(planned["q"]),
            distance_m=float(abs(np.diff(route.drive.travel(planned["q"]))).sum()),
            arrived=bool(offset[0] < 1e-6 and angle[0] < 1e-6),
            clear=_clear(route, planned, moving=(), stride=1),
        )


def audit(task, seed, stride, execute=False):
    template, size, target = tasks.draw_target(seed, task)
    result = dict(task=task, seed=seed, template=template, size=size, stride=stride, drives=[])
    try:
        station = build_station(seed, **tasks.resolve(task, target.key, seed))
        result["ticks"] = station.steps
        result["drives"] = drives = list(inspect_route(station, stride))
        if len(drives) != len(station.stops) - 1 or not all(
            d["arrived"] and d["clear"] for d in drives
        ):
            result["failure"] = "Check the planned drive endpoints and sampled clearance"
        if execute:
            outcome = station.score(trials.execute(station))
            result["outcome"] = outcome
            if not outcome["passed"]:
                result["failure"] = outcome["failure"]
    except ValueError as exc:
        result["failure"] = str(exc)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=ROUTES, required=True)
    parser.add_argument(
        "--seeds", type=int, nargs="+", help="Test these seeds instead of the full matrix"
    )
    parser.add_argument(
        "--stride", type=int, default=10, help="Maximum ticks between reference samples"
    )
    parser.add_argument(
        "--execute", action="store_true", help="Also simulate and score each complete route"
    )
    args = parser.parse_args(argv)
    if args.stride < 1:
        parser.error("Use a positive stride")
    versions = runtime.pickup_runtime()
    failed = False
    for seed in args.seeds or matrix(args.task):
        row = audit(args.task, seed, args.stride, args.execute)
        print(json.dumps(dict(runtime=versions, **row), allow_nan=False), flush=True)
        failed |= "failure" in row
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
