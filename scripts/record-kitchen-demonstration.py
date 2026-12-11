"""Record a local native kitchen attempt from a human keyboard or replayed controls."""

import argparse
import json
import threading
import time
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_tasks import register_tasks


class Keyboard:
    """Short deadman timeout for a local viewer, independent of robot sensors."""

    COMMANDS = {
        "W": ("base", 0, 0.50), "S": ("base", 0, -0.50),
        "A": ("base", 1, 0.50), "D": ("base", 1, -0.50),
        "Q": ("base", 2, 0.35), "E": ("base", 2, -0.35),
        "I": ("right", 0, 0.50), "K": ("right", 0, -0.50),
        "J": ("right", 1, 0.50), "L": ("right", 1, -0.50),
        "U": ("right", 2, 0.50), "O": ("right", 2, -0.50),
        "1": ("right", 3, 0.45), "2": ("right", 3, -0.45),
        "3": ("right", 4, 0.45), "4": ("right", 4, -0.45),
        "5": ("right", 5, 0.45), "6": ("right", 5, -0.45),
    }

    def __init__(self):
        self.lock = threading.Lock()
        self.active = False
        self.stop = False
        self.grip = -1.0
        self.latched = {}
        self.event = 0.0

    def key(self, keycode):
        key = chr(keycode).upper() if 0 <= keycode <= 127 else ""
        now = time.monotonic()
        with self.lock:
            if key == "G":
                self.active = True
            elif key == "F":
                self.stop = True
            elif key == " " and now - self.event > 0.32:
                self.grip *= -1
                self.event = now
            elif key in self.COMMANDS:
                part, axis, amount = self.COMMANDS[key]
                self.latched[part, axis] = (now, amount)

    def action(self, composite):
        now = time.monotonic()
        with self.lock:
            right, base = np.zeros(6), np.zeros(3)
            for (part, axis), (time_sent, value) in self.latched.items():
                if now - time_sent < 0.13:
                    (right if part == "right" else base)[axis] = value
            active, stop = self.active, self.stop
            grip = self.grip
        if stop:
            return None
        if not active:
            return False
        if np.any(base):
            right[:] = 0.0
        return composite.create_action_vector({"right": right, "base": base,
                                               "right_gripper": [grip],
                                               "base_mode": 1 if np.any(base) else -1})


def capture(args):
    plan = json.loads(args.plan.read_text())
    group = next(item for item in plan["groups"] if item["id"] == args.group)
    seed = plan["suite"]["seeds"][0] if args.seed is None else args.seed
    if seed not in plan["suite"]["seeds"]:
        raise ValueError("Use an episode seed from the frozen plan")
    config = TaskConfig.from_dict(group["config"])
    source = "human_keyboard" if args.replay is None else "archived_action_replay"
    if args.replay is None and config.robots != ("PandaOmron",):
        raise ValueError("This keyboard calibration is for the native PandaOmron controller")
    args.output.mkdir(parents=True, exist_ok=False)
    register_tasks()
    env = make_environment(config)
    writer, viewer = None, None
    outcome, steps = None, 0
    start_match = None
    method = {"name": source, "runtime": {"uses_privileged_state": False,
              "source_archive_sha256": file_hash(args.replay) if args.replay else None}}
    try:
        observation = env.reset(seed)
        observation.validate(env.spec)
        composite = env.env.robots[0].composite_controller
        if args.replay is None:
            import mujoco.viewer

            keyboard = Keyboard()
            viewer = mujoco.viewer.launch_passive(env.env.sim.model._model, env.env.sim.data._data,
                                                  key_callback=keyboard.key)
            print("Click the viewer, then press G to start and F to save and stop.", flush=True)
            print("WASDQE moves the base. IJKLUO moves the tool. 1–6 rotates it. Space toggles grip.", flush=True)
        else:
            replay = Episode(args.replay)
            if replay.spec.config != env.spec.config or replay.manifest["seed"] != seed:
                raise ValueError("Source actions need the same native configuration and seed")
            start_match = bool(np.array_equal(replay.data["state"][0], observation.state) and all(
                np.array_equal(pixels, observation.images[name]) for name, pixels in replay.images(0).items()
            ))
            if not start_match:
                raise ValueError("Replay start does not match the source public observation")
            control = iter(replay.data["action"])
        writer = EpisodeWriter(args.output, env.spec, observation, seed=seed, policy=method)
        while steps < config.max_steps:
            start = time.monotonic()
            if viewer is not None:
                if not viewer.is_running():
                    break
                action = keyboard.action(composite)
                if action is None:
                    break
                if action is False:
                    viewer.sync()
                    time.sleep(0.03)
                    continue
            else:
                action = next(control, None)
                if action is None:
                    break
            action = env.spec.validate_action(action)
            outcome = env.step(action)
            writer.append(action, outcome)
            steps += 1
            if viewer is not None:
                viewer.sync()
                time.sleep(max(0.0, 1.0 / config.control_hz - (time.monotonic() - start)))
            if outcome.terminated or outcome.truncated:
                break
        archive = None
        success = outcome is not None and outcome.success is True
        if steps:
            archive = args.output / "demonstration.zip"
            writer.save(archive, end_reason="native_success" if success else
                        "horizon" if (outcome.terminated or outcome.truncated) else "operator_stop")
            if Episode(archive).summary()["success"] is not success:
                raise ValueError("Capture outcome differs from reopened archive")
        report = {"source": source, "group": args.group, "seed": seed, "steps": steps,
                  "plan_sha256": digest(plan), "success": success if steps else None,
                  "initial_public_match": start_match, "archive_sha256": file_hash(archive) if archive else None}
        write_json(args.output / "summary.json", report)
        print(json.dumps(report, indent=2))
    finally:
        if viewer is not None:
            viewer.close()
        if writer is not None:
            writer.close()
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--group", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--replay", type=Path, help="Replay a native archive without labeling it human data")
    capture(parser.parse_args())


if __name__ == "__main__":
    main()
