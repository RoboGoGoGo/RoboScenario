"""Edit drive() to collect your own paths with ./roboscenario python examples/generate_paths.py."""

import argparse
from pathlib import Path

from roboscenario import audit_paths, generate_paths
from roboscenario.vla import TrainingSet


def drive(scene, seed):
    """Each call starts with a fresh robot and the assigned scene.goal."""
    if scene.goal in ("still", "hold"):
        scene.hold(steps=92)
        return
    commands = scene.sample_path(seed)
    # Experiment with a different grasp or respond to scene.observe() here.
    for action in commands:
        scene.step(action)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?")
    parser.add_argument("--task", choices=["transfer", "mug", "drawer"], default="transfer")
    parser.add_argument(
        "--asset", type=Path, help="Local turbosquid_objects directory or white_cabinet.xml"
    )
    parser.add_argument("--seed", type=int, default=6200)
    parser.add_argument("--train", type=int, default=2)
    parser.add_argument("--development", type=int, default=0)
    parser.add_argument("--test", type=int, default=1)
    parser.add_argument("--paths", type=int, default=2, help="Routes per transfer and layout")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    directory = args.directory or Path("runs/workspace/vla") / f"generated-{args.task}"
    summary = generate_paths(
        directory,
        program=drive,
        task=args.task,
        asset=args.asset,
        seed=args.seed,
        train=args.train,
        development=args.development,
        test=args.test,
        paths=args.paths,
        reserved_goal="green-orange" if args.task == "transfer" else None,
        workers=args.workers,
        resume=args.resume,
    )
    print("Generated", summary, flush=True)
    checked = audit_paths(directory, workers=args.workers, asset=args.asset)
    if checked != summary:
        raise RuntimeError("Replay produced different results")
    print("Replayed all attempts in", directory.resolve())
    data = TrainingSet(directory)
    if len(data):
        first = next(data.samples(chunk_size=16))
        print("Instruction", first["inputs"]["instruction"])
        print("Cameras", list(first["inputs"]["rgb"]))
        print("First target XYZ and force", first["action"][0])


if __name__ == "__main__":
    main()
