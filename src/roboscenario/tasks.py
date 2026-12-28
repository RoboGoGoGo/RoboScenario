"""Object-directed tasks and their executable Home Kitchen bindings."""

from dataclasses import asdict, dataclass

from . import HOME
from .kitchen import DT
from .kitchen.counter import FOOD_SETS, INGREDIENTS

LIFT_M = 0.08
HOLD_TICKS = 25
MAX_SHIFT_M = 0.005


@dataclass(frozen=True)
class Target:
    key: str
    label: str
    asset: str
    ingredients: tuple[str, ...] | None = None


CUP_TARGETS = (
    Target("mug", "Cortado mug", "cortado_mug"),
    Target("cup", "Porcelain cup", "porcelain_demitasse"),
)
FOOD_TARGETS = tuple(
    Target(key, key.capitalize(), asset, next(pair for pair in FOOD_SETS if key in pair))
    for key, asset in INGREDIENTS.items()
)


@dataclass(frozen=True)
class Task:
    action: str
    label: str
    targets: tuple[Target, ...]
    command_pattern: str
    destination: str | None
    criteria: str

    def command(self, target):
        return self.command_pattern.format(target.key)

    def describe(self):
        return dict(
            action=self.action,
            label=self.label,
            criteria=self.criteria
            + f" Leave other objects within {MAX_SHIFT_M * 1000:g} mm of their starts.",
            targets=[dict(**asdict(t), command=self.command(t)) for t in self.targets],
        )


LIFT = Task(
    "lift",
    "Lift",
    CUP_TARGETS + FOOD_TARGETS,
    "lift_{}",
    None,
    f"Keep the object at least {LIFT_M * 1000:g} mm above its start, held by both fingers "
    f"without counter support for the final {HOLD_TICKS * DT * 1000:g} ms.",
)
PLACE = Task(
    "place",
    "Place in bowl",
    FOOD_TARGETS,
    "{}_bowl",
    "bowl",
    f"Lift at least {LIFT_M * 1000:g} mm with both fingers. Release the object "
    "inside the bowl and let it settle upright.",
)
TASKS = (LIFT, PLACE)


def resolve(action, object_key):
    """Resolve the requested action first, then choose a compatible physical setup."""
    for task in TASKS:
        if task.action == action:
            for target in task.targets:
                if target.key == object_key:
                    return dict(
                        room=HOME, task=task.command(target), ingredients=target.ingredients
                    )
            choices = ", ".join(t.key for t in task.targets)
            raise ValueError(f"Choose an object for {action} from {choices}")
    raise ValueError(f"Unknown action {action!r}")


def run(action, object_key, *, seed=100, control="teacher", save=None, preview=False):
    """Simulate and score a task, optionally saving the original replay format."""
    from .kitchen.outcomes import score
    from .kitchen.station import Station
    from .kitchen.trials import collect, run_controller

    spec = resolve(action, object_key)
    if control not in ("teacher", "weak", "stationary"):
        raise ValueError("Choose teacher, weak or stationary control")
    playback = {}
    if save is not None:
        if preview:
            raise ValueError("Choose a preview or a saved recording")
        manifest = collect(save, seed=seed, controller=control, **spec)
        outcome = manifest["outcome"]
        instruction = manifest["instruction"]
    else:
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
        **spec,
        **playback,
    )


def main(argv=None):
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(prog="roboscenario task", description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for task in TASKS:
        command = actions.add_parser(task.action, help=task.label, description=task.criteria)
        command.add_argument("object", choices=[t.key for t in task.targets])
        command.add_argument("--seed", type=int, default=100)
        command.add_argument(
            "--control", choices=("teacher", "weak", "stationary"), default="teacher"
        )
        command.add_argument("--save", type=Path, help="Save replayable motion in a new directory")
    args = parser.parse_args(argv)
    try:
        result = run(args.action, args.object, seed=args.seed, control=args.control, save=args.save)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["outcome"]["passed"] else 1
