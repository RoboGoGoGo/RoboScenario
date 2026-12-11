"""Native shared-controller Panda cloth check; no datasets or saved episodes.

--paired replays identical arm references in memory with open jaws. The closed
check requires an uninterrupted unsupported hold, gentle lowering and release.
"""

import argparse
import copy
import json
from pathlib import Path

import numpy as np

from roboscenario.panda_cloth_scene import PandaClothScene


def make_scene(args, *, initial_joints=None):
    scene_type = PandaClothScene
    if args.scene == "laundry":
        from roboscenario.laundry_panda_cloth_scene import LaundryPandaClothScene
        from roboscenario.panda_material_profile import READY_JOINTS

        scene_type = LaundryPandaClothScene
        if initial_joints is None:
            initial_joints = READY_JOINTS
    return scene_type(
        pad_profile=args.pad_profile,
        contact_mode=args.contact_mode,
        substep=args.substep,
        initial_joints=initial_joints,
    )


def check_state(scene):
    metrics = scene.metrics()
    if not metrics["finite"] or metrics["native_step_peak_edge_strain"] > 0.1:
        raise RuntimeError("Native cloth physics exceeded its diagnostic limits.")
    if np.any(scene.data.xfrc_applied) or np.any(scene.data.qfrc_applied):
        raise RuntimeError("Use native actuator forces only.")


def report(scene, stage, *, control=False):
    value = {
        "stage": stage,
        "open_jaw_control": control,
        "pad_profile": scene.pad_profile,
        "simulation_time_s": float(scene.data.time),
        "recording": False,
        "scene": scene.mode,
        **scene.contact_state(),
        **scene.metrics(),
        **scene.task.status(),
        "servo": getattr(scene, "last_servo", None),
        "observed_hem_m": None
        if scene.task.vertex is None
        else scene.data.flexvert_xpos[scene.task.vertex].tolist(),
    }
    print(json.dumps(value), flush=True)
    return value


def preview_contact(scene, path):
    from PIL import Image

    camera = copy.copy(scene.camera)
    scene.camera.lookat[:] = scene.data.site_xpos[scene.site]
    scene.camera.distance, scene.camera.azimuth, scene.camera.elevation = 0.55, 125, -15
    scene.renderer.update_scene(scene.data, camera=scene.camera)
    Image.fromarray(scene.renderer.render()).save(path)
    scene.renderer.update_scene(scene.data, camera="robot0_eye_in_hand")
    target = Path(path)
    Image.fromarray(scene.renderer.render()).save(
        target.with_name(target.stem + "-wrist" + target.suffix)
    )
    scene.camera = camera
    scene.renderer.update_scene(scene.data, camera=scene.camera)


def run_closed(args):
    scene = make_scene(args)
    references, checkpoints, stages = [], {}, {}
    try:
        initial = dict(
            joints=scene.ready_joints.copy(),
            qpos=scene.data.qpos.copy(),
            qvel=scene.data.qvel.copy(),
            ctrl=scene.data.ctrl.copy(),
            cloth=scene.data.flexvert_xpos.copy(),
        )
        print(
            json.dumps(
                dict(initial_joint_configuration=initial["joints"].tolist(), recording=False)
            ),
            flush=True,
        )

        def recorded_tick():
            references.append((scene.qdes.copy(), scene.vdes.copy()))

        def stage_event(name):
            checkpoints[len(references)] = name
            stages[name] = report(scene, name)
            if name == "closed-hold" and args.preview:
                preview_contact(scene, args.preview)

        scene.task.on_tick, scene.task.on_stage = recorded_tick, stage_event
        scene.task.start_grip()
        while scene.task.phase not in ("held", "failed"):
            scene.advance(10)
        if scene.task.phase == "failed":
            return False, None
        held = stages["lifted"]
        scene.task.start_release()
        while scene.task.phase not in ("released", "failed"):
            scene.advance(10)
        if scene.task.phase == "failed":
            return False, None
        released = stages["released"]
        baseline = stages["settled"]["mean_height_m"]
        passed = (
            held["opposing_pad_contacts"] == 2
            and not held["external_supports"]
            and not held["near_static_surfaces"]
            and held["mean_height_m"] - baseline > 0.15
            and held["checked_hold_ticks"] >= 150
            and held["minimum_hold_pad_contacts"] == 2
            and held["hold_clear"]
            and released["opposing_pad_contacts"] == 0
            and held["mean_height_m"] - released["mean_height_m"] > 0.15
            and scene.peak_edge_strain < 0.05
        )
        print(
            json.dumps(
                dict(
                    grasp_release_check_passed=bool(passed),
                    peak_edge_strain=scene.peak_edge_strain,
                    recording=False,
                )
            ),
            flush=True,
        )
        return passed, (references, checkpoints, initial)
    finally:
        scene.close()


def run_control(args, replay):
    references, checkpoints, initial = replay
    scene = make_scene(args, initial_joints=initial["joints"])
    stages, transport_peak = {}, None
    try:
        assert float(scene.data.time) == 0
        for name in ("qpos", "qvel", "ctrl"):
            assert np.array_equal(getattr(scene.data, name), initial[name]), name
        assert np.array_equal(scene.data.flexvert_xpos, initial["cloth"])
        print(json.dumps(dict(control_initial_state_matched=True, recording=False)), flush=True)
        for index, (q, v) in enumerate(references, 1):
            scene.qdes[:], scene.vdes[:] = q, v
            scene.finger_targets[:] = [0.04, -0.04]
            scene.tick()
            check_state(scene)
            height = float(scene.data.flexvert_xpos[:, 2].mean())
            if transport_peak is not None:
                transport_peak = max(transport_peak, height)
            if index in checkpoints:
                name = checkpoints[index]
                if name == "rotated":
                    transport_peak = height
                stages[name] = report(scene, name, control=True)
        baseline, held = stages["settled"]["mean_height_m"], stages["lifted"]
        passed = held["opposing_pad_contacts"] < 2 and transport_peak - baseline < 0.06
        print(
            json.dumps(
                dict(
                    open_jaw_control_passed=bool(passed),
                    control_peak_mean_lift_m=transport_peak - baseline,
                    recording=False,
                )
            ),
            flush=True,
        )
        return passed
    finally:
        scene.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", choices=("support", "laundry"), default="support")
    parser.add_argument("--pad-profile", choices=("source", "experimental"), default="source")
    parser.add_argument("--contact-mode", choices=("passive", "ipc"), default="passive")
    parser.add_argument("--substep", type=float, choices=(0.0005, 0.001), default=0.0005)
    parser.add_argument("--paired", action="store_true")
    parser.add_argument(
        "--preview", help="Optional single static image of the closed contact check."
    )
    args = parser.parse_args()
    passed, replay = run_closed(args)
    if args.paired:
        passed = passed and run_control(args, replay)
        print(
            json.dumps(dict(paired_qualification_passed=bool(passed), recording=False)), flush=True
        )
    if not passed:
        raise SystemExit(
            "Panda cloth manipulation is not qualified; inspect the native diagnostics."
        )


if __name__ == "__main__":
    main()
