"""Recorded scripted mobile cleanup, with native camera frames and live progress."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import time
import traceback
from pathlib import Path

from .generate import write_json
from .household_mobile_task import revision as mobile_revision

SCHEMA = "roboscenario-household-cleanup-v1"
PROGRESS_SCHEMA = "roboscenario-household-cleanup-progress-v1"


def revision():
    root = Path(__file__).parent
    hashes = [mobile_revision()]
    for name in ("household_cleanup.py", "household_mobile_navigation.py", Path(__file__).name):
        hashes.append(hashlib.sha256((root / name).read_bytes()).hexdigest())
    return hashlib.sha256("\n".join(hashes).encode()).hexdigest()


def run_trial(seed, output, *, cancelled=lambda: False):
    import mujoco
    import numpy as np
    import robosuite
    from PIL import Image
    from robosuite import macros

    from .household_cleanup import ASSETS, CleanupController, initialize_cleanup
    from .household_mobile_env import make_native

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    frames = output / "frames"
    frames.mkdir()
    started = time.monotonic()
    source_revision = revision()
    sources = output / "sources"
    for name in (
        "household_cleanup_trials.py",
        "household_cleanup.py",
        "household_mobile_env.py",
        "household_mobile_task.py",
        "household_mobile_navigation.py",
        "household_robot.py",
        "household_pick_controller.py",
        "household_stances.py",
        "household_ik.py",
        "household_move_controller.py",
        "household_fixture_controller.py",
        "domestic_model.py",
        "domestic_geometry.py",
        "domestic_assets.py",
        "laundry_assets.py",
        "textures/linen-weave.png",
    ):
        target = sources / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(__file__).parent / name, target)
    receipt = dict(
        schema=SCHEMA,
        task_revision=source_revision,
        seed=seed,
        assets=ASSETS,
        room="living-room",
        policy="scripted",
        manual_assistance=False,
        lid_initialization="preset open; no opening credit",
        initial_native_resets=1,
        native_resets_between_tasks=0,
        seed_variation="car XY only +/- 0.012 m; five other initial toy poses fixed",
        mujoco_version=mujoco.__version__,
        robosuite_version=robosuite.__version__,
        camera="play",
        camera_sampling_hz=4,
        preview_playback_speed=5,
        control_hz=20,
        base_dynamics="actuated planar slide/slide/yaw; no wheel dynamics or tipping",
        recording_runtime=dict(
            renderer=os.environ.get("MUJOCO_GL", "default"),
            numba_disable_jit=os.environ.get("NUMBA_DISABLE_JIT"),
            mesa_extension_override=os.environ.get("MESA_EXTENSION_OVERRIDE"),
        ),
        results=[],
    )
    native = None
    trace, image_index, gif = [], [], []
    last_sample = None

    def publish(phase, stage="setup", asset=None, sample=None):
        write_json(
            output / "progress.json",
            dict(
                schema=PROGRESS_SCHEMA,
                task_revision=source_revision,
                seed=seed,
                steps=len(trace),
                updated_at=time.time(),
                phase=phase,
                stage=stage,
                asset=asset,
                completed=sum(row["passed"] for row in receipt["results"]),
                total=len(ASSETS),
                frame_ready=(output / "current.jpg").is_file(),
                sample=sample,
            ),
        )

    def camera_frame():
        nonlocal last_sample
        sample_time = native.camera_sample_times.get("play_image")
        if sample_time is None or sample_time == last_sample:
            return
        pixels = np.asarray(native._get_observations()["play_image"])[
            :: (-1 if macros.IMAGE_CONVENTION == "opengl" else 1)
        ].copy()
        image = Image.fromarray(pixels)
        name = f"{len(image_index):06d}.jpg"
        image.save(frames / name, format="JPEG", quality=85)
        temporary = output / "current.jpg.tmp"
        image.save(temporary, format="JPEG", quality=85)
        temporary.replace(output / "current.jpg")
        image_index.append(
            dict(
                file="frames/" + name,
                control_step=len(trace),
                native_time_s=float(native.sim.data._data.time),
                sample_time_s=float(sample_time),
            )
        )
        if len(image_index) % 5 == 1:
            gif.append(image)
        last_sample = sample_time

    class RecordingController(CleanupController):
        def step(self, goal, grip=-1.0, base=(0.0, 0.0, 0.0), stage="hold"):
            if cancelled():
                raise InterruptedError("Cleanup stopped by user")
            super().step(goal, grip, base, stage)
            camera_frame()
            if len(trace) % 5 == 0:
                publish("running", stage, self.asset, self.sample(stage))

    try:
        publish("preparing")
        native = make_native(
            asset="toy-car",
            seed=seed,
            has_renderer=False,
            has_offscreen_renderer=True,
            use_camera_obs=True,
            camera_names=["play"],
            camera_heights=384,
            camera_widths=576,
            control_freq=20,
            horizon=24000,
            ignore_done=True,
        )
        initialize_cleanup(native, seed)
        native._observables["play_image"].update(0, native._obs_cache, force=True)
        (output / "model.xml").write_text(native.model.get_xml())
        camera_frame()
        controller = RecordingController(native, trace=trace, receipt=receipt)
        for asset in ASSETS:
            controller.deliver(asset)
        hold = controller.data.qpos[controller.qids].copy()
        settled, final = 0, {}
        for _ in range(40):
            controller.step(hold, -1.0, stage="global-settle")
            final = {name: meter.evidence() for name, meter in controller.meters.items()}
            valid = all(
                s["inside"]
                and s["receiver_floor_supported"]
                and s["released"]
                and s["speed_m_s"] < 0.05
                for s in final.values()
            )
            settled = settled + 1 if valid else 0
            if settled >= 20:
                break
        receipt.update(
            passed=settled >= 20,
            final=final,
            global_settled_ticks=settled,
            routes=controller.routes,
        )
    except (Exception, KeyboardInterrupt) as exc:
        receipt.update(
            passed=False,
            error=type(exc).__name__ + ": " + str(exc),
            cancelled=isinstance(exc, (InterruptedError, KeyboardInterrupt)),
            traceback=traceback.format_exc(),
            planner_diagnostics=getattr(exc, "diagnostics", {}),
        )
    finally:
        execution_finished = time.monotonic()
        publish("saving")
        if native is not None:
            native.close()
        receipt["source_changed"] = revision() != source_revision
        receipt["passed"] = bool(receipt.get("passed") and not receipt["source_changed"])
        if gif:
            gif[0].save(
                output / "robot.gif", save_all=True, append_images=gif[1:], duration=250, loop=0
            )
        receipt.update(
            steps=len(trace),
            camera_samples=len(image_index),
            execution_seconds=execution_finished - started,
            wall_seconds=time.monotonic() - started,
            physics_valid=not receipt.get("source_changed")
            and not any(
                word in receipt.get("error", "")
                for word in ("Native clock", "Invalid native physics", "External assistance")
            ),
        )
        write_json(output / "camera-samples.json", image_index)
        write_json(output / "trace.json", trace)
        write_json(output / "summary.json", receipt)
        publish("complete" if receipt["passed"] else "failed")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=4101)
    parser.add_argument("--task-revision", default=None)
    args = parser.parse_args(argv)
    if args.task_revision is not None and args.task_revision != revision():
        parser.error("The cleanup source changed; start a fresh trial")
    stop = False

    def cancel(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    result = run_trial(args.seed, args.output, cancelled=lambda: stop)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in ("traceback", "routes", "results", "final", "bounded_release")
            }
        ),
        flush=True,
    )
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
