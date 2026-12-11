"""Record contact-scored robot trials, including unsuccessful episodes."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import time
from pathlib import Path

import numpy as np

from .generate import write_json
from .household_pick_controller import HouseholdPickController
from .household_robot import make_adapter, task_config


def contact_report(env):
    import mujoco

    model, data = env.sim.model._model, env.sim.data._data
    rows, force = [], np.empty(6)
    for i, contact in enumerate(data.contact[: data.ncon]):
        names = [model.geom(g).name for g in (contact.geom1, contact.geom2)]
        if not any(name.startswith(("robot0_", "gripper0_")) for name in names):
            continue
        mujoco.mj_contactForce(model, data, i, force)
        if all(name.startswith(("robot0_", "gripper0_")) for name in names) and force[0] < 1:
            continue
        if force[0] > 0.05:
            rows.append(
                dict(geoms=names, normal_force_n=float(force[0]), position_m=contact.pos.tolist())
            )
    return rows


def run_trial(config, seed, output, policy="scripted", cancelled=lambda: False):
    from robogogogo.workbench.episodes import EpisodeWriter

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    progress_identity = dict(
        schema="roboscenario-household-robot-progress-v1",
        task_revision=config.kwargs["task_revision"],
        seed=seed,
        asset=config.kwargs["asset"],
        goal=config.kwargs["goal"],
        max_steps=config.max_steps,
    )
    write_json(
        output / "progress.json",
        dict(
            **progress_identity,
            steps=0,
            updated_at=time.time(),
            phase="preparing",
            stage="setup",
            frame_ready=False,
        ),
    )
    adapter = make_adapter(config)
    writer = None
    trace = []
    images = []
    try:
        initial = adapter.reset(seed)
        sources = output / "sources"
        sources.mkdir()
        for name in (
            "household_robot.py",
            "household_pick_controller.py",
            "household_stances.py",
            "household_ik.py",
            "household_move_controller.py",
            "household_fixture_controller.py",
            "household_trials.py",
            "domestic_model.py",
            "domestic_geometry.py",
            "domestic_assets.py",
            "laundry_assets.py",
            "textures/linen-weave.png",
        ):
            target = sources / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(__file__).parent / name, target)
        (output / "model.xml").write_text(adapter.env.model.get_xml())
        writer = EpisodeWriter(
            output, adapter.spec, initial, seed=seed, policy="household:" + policy
        )
        if policy == "scripted" and config.kwargs["goal"] in ("open", "close"):
            from .household_fixture_controller import HouseholdFixtureController

            controller = HouseholdFixtureController(adapter.env)
        elif policy == "scripted" and config.kwargs["goal"] == "move":
            from .household_move_controller import HouseholdMoveController

            controller = HouseholdMoveController(adapter.env)
        else:
            controller = HouseholdPickController(adapter.env) if policy == "scripted" else None
        rng = np.random.default_rng(seed)
        camera = next(iter(initial.images), None)

        def publish_progress(steps, phase, sample=None, pixels=None):
            if pixels is not None:
                from PIL import Image

                temporary = output / "current.jpg.tmp"
                Image.fromarray(pixels).save(temporary, format="JPEG", quality=85)
                temporary.replace(output / "current.jpg")
            write_json(
                output / "progress.json",
                dict(
                    **progress_identity,
                    steps=steps,
                    updated_at=time.time(),
                    phase=phase,
                    stage=controller.stage if controller else policy,
                    frame_ready=(output / "current.jpg").is_file(),
                    grasp_passed=bool(adapter.env.ever_grasped),
                    lift_passed=bool(adapter.env.ever_lifted),
                    physics_valid=True if sample is None else sample["physics_valid"],
                    **(
                        {
                            key: sample[key]
                            for key in (
                                "grasped",
                                "lift_m",
                                "move_progress_m",
                                "inside",
                                "supported",
                                "released",
                            )
                        }
                        if sample
                        else {}
                    ),
                    **(
                        {
                            key: sample[key]
                            for key in (
                                "fixture_fraction",
                                "fixture_travel",
                                "fixture_unit",
                                "handle_contact",
                            )
                        }
                        if sample and "fixture_fraction" in sample
                        else {}
                    ),
                ),
            )

        if initial.images:
            from PIL import Image

            Image.fromarray(initial.images[camera]).save(output / "initial.png")
        publish_progress(0, "running", pixels=initial.images.get(camera))
        execution_started = time.monotonic()
        for step in range(config.max_steps):
            if controller is not None:
                action = controller.action()
            elif policy == "zero":
                action = np.r_[np.zeros(len(adapter.spec.action_low) - 1), -1.0]
            else:
                action = rng.uniform(adapter.spec.action_low, adapter.spec.action_high)
            result = adapter.step(action)
            writer.append(action, result)
            sample = dict(
                step=step + 1,
                stage=controller.stage if controller else policy,
                **result.diagnostics["household"],
                eef_m=adapter.env.robots[0].part_controllers["right"].ref_pos.tolist(),
                arm_joints_rad=adapter.env.robots[0]._joint_positions.tolist(),
            )
            if step % 10 == 0:
                sample["robot_contacts"] = contact_report(adapter.env)
            trace.append(sample)
            if step % 5 == 0:
                publish_progress(step + 1, "running", sample, result.observation.images.get(camera))
            if result.observation.images and step % 5 == 0:
                from PIL import Image

                images.append(Image.fromarray(result.observation.images[camera]).resize((576, 384)))
            if result.terminated or result.truncated or cancelled():
                break
        execution_finished = time.monotonic()
        physics_valid = all(s["physics_valid"] for s in trace)
        reason = (
            "physics-error"
            if not physics_valid
            else "cancelled"
            if cancelled()
            else "success"
            if result.success
            else "horizon"
        )
        publish_progress(step + 1, "saving", trace[-1])
        writer.save(output / "episode.rwepisode", end_reason=reason)
        if result.observation.images:
            from PIL import Image

            final = Image.fromarray(result.observation.images[camera])
            final.save(output / "final.png")
            if images:
                images[0].save(
                    output / "robot.gif",
                    save_all=True,
                    append_images=[*images[1:], final.resize((576, 384))],
                    duration=[250] * len(images) + [1500],
                    loop=0,
                )
        finished = time.monotonic()
        receipt = dict(
            schema="roboscenario-household-robot-trial-v1",
            seed=seed,
            policy=policy,
            end_reason=reason,
            config=config.to_dict(),
            environment=adapter.spec.to_dict(),
            recording_runtime=dict(
                renderer=os.environ.get("MUJOCO_GL", "default"),
                numba_disable_jit=os.environ.get("NUMBA_DISABLE_JIT") == "1",
                mesa_extension_override=os.environ.get("MESA_EXTENSION_OVERRIDE"),
                camera_sampling_hz=adapter.spec.task_metadata["camera_sampling_hz"],
            ),
            trial_driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            steps=step + 1,
            wall_seconds=finished - started,
            phase_seconds=dict(
                preparing=execution_started - started,
                executing=execution_finished - execution_started,
                saving=finished - execution_finished,
            ),
            passed=bool(result.success),
            physics_valid=physics_valid,
            peak_lift_m=adapter.env.peak_lift,
            opposing_contact_ticks=sum(bool(s["grasped"]) for s in trace),
            grasp_passed=adapter.env.ever_grasped,
            lift_passed=adapter.env.ever_lifted,
            placement_passed=adapter.env.place_ticks >= 20,
            move_passed=adapter.env.move_ticks >= 20,
            move_progress_m=trace[-1]["move_progress_m"],
            fixture_passed=adapter.env.fixture_ticks >= 20,
            handle_contact_passed=adapter.env.ever_handle_contact,
            **(
                {
                    key: trace[-1][key]
                    for key in (
                        "fixture_position",
                        "fixture_fraction",
                        "fixture_travel",
                        "fixture_unit",
                    )
                }
                if config.kwargs["goal"] in ("open", "close")
                else {}
            ),
            trace=trace,
            controller_events=getattr(controller, "events", []),
            scope="Native Panda arm and gripper actions from a declared stationary stance. Scripted feedback reads simulator state; this is not a learned-policy result or navigation qualification.",
        )
        write_json(output / "summary.json", receipt)
        publish_progress(
            step + 1,
            "error" if not physics_valid else "cancelled" if cancelled() else "complete",
            trace[-1],
            result.observation.images.get(camera),
        )
        return receipt
    finally:
        if writer is not None:
            writer.close()
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("audit", "render"), default="audit")
    parser.add_argument("--room", choices=("living-room", "bedroom"), default="living-room")
    parser.add_argument("--asset", default="robot-toy")
    parser.add_argument(
        "--goal", choices=("lift", "move", "basket", "toy-chest", "open", "close"), default="lift"
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[4101, 4111, 4127])
    parser.add_argument("--policy", choices=("scripted", "zero", "random"), default="scripted")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lid-open", action="store_true")
    parser.add_argument("--task-config", type=Path, help="Exact submitted TaskConfig JSON")
    args = parser.parse_args()
    if (
        not args.seeds
        or len(args.seeds) > 20
        or len(set(args.seeds)) != len(args.seeds)
        or any(s < 0 or s >= 2**32 for s in args.seeds)
    ):
        parser.error("Choose one to twenty distinct nonnegative seeds")
    args.output.mkdir(parents=True, exist_ok=False)
    stopped = False

    def stop(signum, frame):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    pinned = None
    if args.task_config:
        from robogogogo.workbench.contracts import TaskConfig

        pinned = TaskConfig.from_dict(json.loads(args.task_config.read_text()))

    rows = []
    for i, seed in enumerate(args.seeds):
        config = task_config(
            args.room,
            args.asset,
            args.goal,
            cameras=("manipulation",) if args.mode == "render" and i == 0 else (),
            lid_open=args.lid_open,
        )
        if pinned is not None:
            from dataclasses import replace

            config = replace(pinned, cameras=pinned.cameras if i == 0 else ())
        receipt = run_trial(
            config, seed, args.output / f"seed-{seed}", args.policy, lambda: stopped
        )
        row = {
            key: receipt[key]
            for key in (
                "seed",
                "passed",
                "steps",
                "peak_lift_m",
                "opposing_contact_ticks",
                "grasp_passed",
                "lift_passed",
                "placement_passed",
                "wall_seconds",
                "end_reason",
                "physics_valid",
                "move_passed",
                "move_progress_m",
            )
        }
        if config.kwargs["goal"] in ("open", "close"):
            row.update(
                {
                    key: receipt[key]
                    for key in (
                        "fixture_passed",
                        "handle_contact_passed",
                        "fixture_fraction",
                        "fixture_travel",
                        "fixture_unit",
                    )
                }
            )
        rows.append(row)
        summary = dict(
            schema="roboscenario-household-robot-campaign-v1",
            room=config.kwargs["room"],
            asset=config.kwargs["asset"],
            goal=config.kwargs["goal"],
            task_revision=config.kwargs["task_revision"],
            policy=args.policy,
            runs=rows,
            successes=sum(r["passed"] for r in rows),
            trials=len(rows),
            passed=all(r["passed"] for r in rows),
            physics_errors=sum(not r["physics_valid"] for r in rows),
            scope=receipt["scope"],
        )
        write_json(args.output / "summary.json", summary)
        print(json.dumps(row), flush=True)
        if stopped:
            return 130
    return 2 if summary["physics_errors"] else 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
