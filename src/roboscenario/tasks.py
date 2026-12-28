"""Lift objects in shuffled kitchens."""

from dataclasses import dataclass

from .kitchen import DT
from .shuffle import COUNTERS, FRONTS, KITCHENS, choose

LIFT_M = 0.08
HOLD_TICKS = 25
MAX_SHIFT_M = 0.005


@dataclass(frozen=True)
class Target:
    key: str
    label: str
    asset: str
    companions: tuple[str, ...]


CUPS = ("cortado_mug", "porcelain_demitasse")
PRODUCE = (("salad_tomato", "egg"), ("lime", "plum"))
TARGETS = (
    Target("mug", "Cortado mug", CUPS[0], CUPS),
    Target("cup", "Porcelain cup", CUPS[1], CUPS),
    Target("tomato", "Tomato", "salad_tomato", PRODUCE[0]),
    Target("egg", "Egg", "egg", PRODUCE[0]),
    Target("lime", "Lime", "lime", PRODUCE[1]),
    Target("plum", "Plum", "plum", PRODUCE[1]),
)


@dataclass(frozen=True)
class Task:
    action: str
    label: str
    targets: tuple[Target, ...]
    criteria: str

    def describe(self):
        return dict(
            action=self.action,
            label=self.label,
            criteria=self.criteria
            + f" Leave other objects within {MAX_SHIFT_M * 1000:g} mm of their starts.",
            targets=[dict(key=t.key, label=t.label, asset=t.asset) for t in self.targets],
        )


LIFT = Task(
    "lift",
    "Lift",
    TARGETS,
    f"Keep the object at least {LIFT_M * 1000:g} mm above its start, held by both fingers "
    f"without counter support for the final {HOLD_TICKS * DT * 1000:g} ms.",
)
TASKS = (LIFT,)


def catalog():
    return [task.describe() for task in TASKS]


def shuffle(seed):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Expected a uint32 seed")
    return dict(
        seed=seed,
        scene=choose(seed, "kitchen", KITCHENS),
        object=choose(seed, "object", LIFT.targets).key,
        design=dict(
            fronts=choose(seed, "fronts", FRONTS), counter=choose(seed, "counter", COUNTERS)
        ),
    )


def resolve(action, object_key, seed=100):
    if action != LIFT.action:
        raise ValueError(f"Unknown action {action!r}")
    recipe = shuffle(seed)
    for target in TARGETS:
        if target.key == object_key:
            return dict(room=recipe["scene"], target=target, design=recipe["design"])
    raise ValueError("Unknown pickup object")


def setup(action, object_key, seed):
    """Build the requested start directly, including the arm's actual reset pose."""
    from . import workspace
    from .kitchen.station import Station

    station = Station(seed, **resolve(action, object_key, seed))
    arm = station.arm
    reset = dict(zip(station.model.joint_names, station.start, strict=True))
    return dict(
        action=action,
        object=object_key,
        seed=seed,
        scene=station.room,
        design=station.design,
        instruction=station.instruction,
        subject=arm.base.name,
        target=station.item,
        payload=[*station.items, station.support],
        instances=[
            workspace._instance(place, arm.rig if place == arm.base else None)
            for place in station.places
        ],
        start_motion={
            arm.base.name + "." + key: [workspace._matrix(arm.base.root @ transform)]
            for key, transform in arm.rig.transforms(reset).items()
            if key != "base"
        },
    )


def round_setup(seed):
    return setup(LIFT.action, shuffle(seed)["object"], seed)


def record(workspace, seed, demo=False):
    from . import workspace_runs

    recipe = shuffle(seed)
    return workspace_runs.run(
        workspace,
        recipe["scene"],
        LIFT.action,
        "teacher",
        dict(seed=seed, demo=demo, design=recipe["design"], object=recipe["object"]),
    )


def run(action, object_key, *, seed=100, control="teacher", preview=False):
    """Simulate and score one pickup without cameras."""
    from .kitchen.outcomes import score
    from .kitchen.station import Station
    from .kitchen.trials import run_controller

    spec = resolve(action, object_key, seed)
    if control not in ("teacher", "weak", "stationary"):
        raise ValueError("Choose teacher, weak or stationary control")
    playback = {}
    station = Station(seed, **spec)
    data = run_controller(station, control)
    outcome = score(station, data)
    instruction = station.instruction
    if preview:
        from .scene_trials import replay_motion
        from .sensor_sources import KitchenArm

        # Score all 250 Hz samples. Send a lighter 25 Hz preview including the last pose.
        stride = 10
        playback = dict(
            motion=replay_motion(KitchenArm(station, data), station.steps, stride=stride),
            times=[*data["time_s"][:-1:stride].tolist(), float(data["time_s"][-1])],
        )
    return dict(
        action=action,
        object=object_key,
        seed=seed,
        control=control,
        instruction=instruction,
        outcome=outcome,
        scene=spec["room"],
        design=spec["design"],
        **playback,
    )


def main(argv=None):
    import argparse
    import json
    from secrets import randbits

    parser = argparse.ArgumentParser(prog="roboscenario task", description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for task in TASKS:
        command = actions.add_parser(task.action, help=task.label, description=task.criteria)
        command.add_argument("object", nargs="?", choices=[t.key for t in task.targets])
        command.add_argument("--seed", type=int, default=randbits(32))
        command.add_argument(
            "--control", choices=("teacher", "weak", "stationary"), default="teacher"
        )
    args = parser.parse_args(argv)
    try:
        result = run(
            args.action,
            args.object or shuffle(args.seed)["object"],
            seed=args.seed,
            control=args.control,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["outcome"]["passed"] else 1
