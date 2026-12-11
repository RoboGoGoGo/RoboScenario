"""Native full-coordinate soft-toy grasp candidate; no episodes or datasets."""

import argparse
import functools
import json
import os
import runpy
import time
from pathlib import Path

import numpy as np

from roboscenario.flex_proximity import near_static_geometry


@functools.cache
def candidate_class():
    path = Path(__file__).with_name("check-soft-panda-contact.py")
    snapshot = os.environ.get("ROBOSCENARIO_SOFT_CONTACT_SOURCE")
    if snapshot:
        namespace = {"__name__": "soft_contact_candidate", "__file__": str(path)}
        exec(compile(Path(snapshot).read_text(), snapshot, "exec"), namespace)
        return namespace["SoftPandaCandidate"]
    return runpy.run_path(str(path))["SoftPandaCandidate"]


def make_scene(args=None):
    return candidate_class()(
        gripper="Robotiq140Gripper",
        region="torso",
        mechanism="reference",
        contacts=Path(__file__).resolve().parents[1]
        / "runs/robot-mechanisms/robotiq140-knuckle-contacts-v1",
        base=(-0.1, -0.5, 0.4),
        young=getattr(args, "young", 10000.0),
        minimum_width=getattr(args, "minimum_width", 0.012),
        folder=getattr(args, "physical_asset", None),
    )


def report(scene, stage):
    current = scene.data.flexvert_xpos[scene.elements]
    current_edges = np.transpose(current[:, :3] - current[:, 3, None], (0, 2, 1))
    rest_edges = np.transpose(scene.rest[:, :3] - scene.rest[:, 3, None], (0, 2, 1))
    stretches = np.linalg.svd(current_edges @ np.linalg.inv(rest_edges), compute_uv=False)
    value = dict(
        stage=stage,
        **scene.metrics(),
        minimum_principal_stretch=float(stretches.min()),
        maximum_principal_stretch=float(stretches.max()),
        minimum_native_tet_volume_ratio=scene.minimum_native_tet_volume_ratio,
        maximum_native_tet_volume_ratio=scene.maximum_native_tet_volume_ratio,
    )
    print(json.dumps(value), flush=True)
    return value


def run_closed(args):
    scene = make_scene(args)
    refs, stages = [], []
    initial = {name: getattr(scene.data, name).copy() for name in ("qpos", "qvel", "ctrl")}
    initial["vertices"] = scene.data.flexvert_xpos.copy()
    initial["joints"] = scene.qdes.copy()
    scene.on_tick = lambda: refs.append((scene.qdes.copy(), scene.vdes.copy()))
    try:
        for _ in range(30):
            scene.tick()
        stages.append(report(scene, "settled"))
        baseline = stages[-1]["mean_height_m"]
        scene.approach()
        stages.append(report(scene, "approached"))
        scene.close_force = args.close_force
        if not 0 < scene.close_force <= scene.motor_limit:
            raise ValueError("Keep the native finger drive within its declared actuator limit.")
        for _ in range(60):
            scene.tick()
        stages.append(report(scene, "pinched"))
        if min(stages[-1]["pad_forces_N"]) <= 0.05:
            raise RuntimeError("Both native pads must contact before attempting a lift.")
        scene.move(scene.data.site_xpos[scene.site] + [0.25, -0.6, 0.25], 350)
        stages.append(report(scene, "lifted"))
        scene.hold_required = True
        for _ in range(100):
            scene.tick()
            tetra = scene.data.flexvert_xpos[scene.elements]
            margin = float(
                np.max(np.linalg.norm(tetra[:, :, None] - tetra[:, None, :], axis=-1))
            ) + float(scene.model.flex_radius[0])
            if near_static_geometry(
                scene.model, scene.data, scene.data.flexvert_xpos, margin=margin
            ):
                raise RuntimeError("The held soft body remains near a static support.")
        scene.hold_required = False
        held = report(scene, "held")
        stages.append(held)
        if not (
            held["mean_height_m"] - baseline > 0.12
            and scene.checked_hold_substeps >= 4000
            and held["minimum_principal_stretch"] > 0.1
            and held["maximum_principal_stretch"] < 2.0
        ):
            raise RuntimeError("The unsupported hold does not meet the lift/deformation criteria.")
        result = dict(
            hold_passed=True,
            checked_hold_substeps=scene.checked_hold_substeps,
            minimum_hold_pad_force_N=scene.minimum_hold_pad_force,
            results=stages,
            qualified_robot_grasp=False,
            released=False,
        )
        if args.through == "hold":
            return result, (initial, refs, baseline)
        # Feedback-driven lowering uses actuator targets only. The object remains
        # free; floor contact must precede opening to avoid an uncontrolled fall.
        for tick in range(650):
            if scene.data.flexvert_xpos[:, 2].min() < 0.025:
                break
            scene.move(scene.data.site_xpos[scene.site] + [0, 0, -0.002], 2)
            if (tick + 1) % 50 == 0:
                stages.append(report(scene, "lowering"))
        else:
            raise RuntimeError("Native lowering did not reach the floor safely.")
        stages.append(report(scene, "lowered"))
        scene.close_force = 0.0
        for _ in range(100):
            scene.tick()
        released = report(scene, "released")
        stages.append(released)
        if (
            max(released["pad_forces_N"]) > 0.001
            or "floor" not in released["external_supports"]
            or any(n != "floor" for n in released["external_supports"])
        ):
            raise RuntimeError("The soft toy was not released onto the native floor.")
        result["released"] = True
        return result, (initial, refs, baseline)
    except Exception as error:
        args.output.joinpath("closed-failure.json").write_text(
            json.dumps(
                dict(
                    completed=False,
                    error=str(error),
                    results=stages,
                    final=scene.metrics(),
                    qualified_robot_grasp=False,
                    recording=False,
                ),
                indent=2,
            )
            + "\n"
        )
        raise
    finally:
        scene.close()


def run_control(replay, args):
    initial, refs, baseline = replay
    scene = make_scene(args)
    try:
        assert float(scene.data.time) == 0
        for name in ("qpos", "qvel", "ctrl"):
            assert np.array_equal(getattr(scene.data, name), initial[name]), name
        assert np.array_equal(scene.data.flexvert_xpos, initial["vertices"])
        assert np.array_equal(scene.qdes, initial["joints"])
        peak = baseline
        for i, (qdes, vdes) in enumerate(refs):
            scene.qdes, scene.vdes = qdes.copy(), vdes.copy()
            scene.tick()
            if i >= 29:  # The closed run measures lift after its 30 settling ticks.
                peak = max(peak, float(scene.data.flexvert_xpos[:, 2].mean()))
            if (i + 1) % 100 == 0:
                report(scene, "open-jaw-control")
        return dict(
            exact_initial_state_match=True,
            references_replayed=len(refs),
            peak_mean_lift_m=peak - baseline,
            passed=bool(peak - baseline < 0.03),
        )
    finally:
        scene.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--through", choices=("hold", "release"), default="hold")
    parser.add_argument("--paired", action="store_true")
    parser.add_argument("--young", type=float, default=10000.0)
    parser.add_argument("--minimum-width", type=float, default=0.012)
    parser.add_argument("--close-force", type=float, default=0.15)
    parser.add_argument("--physical-asset", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    closed, replay = run_closed(args)
    control = run_control(replay, args) if args.paired else None
    passed = bool(closed["hold_passed"] and closed["released"] and control and control["passed"])
    receipt = dict(
        closed=closed,
        control=control,
        passed=passed,
        qualified_robot_grasp=passed,
        public_profile_enabled=False,
        recording=False,
        authored_young_pa=args.young,
        closing_torque_nm=args.close_force,
        physical_material_calibration=False,
        physical_asset=str(args.physical_asset)
        if args.physical_asset
        else "teddy-soft-regular-grid-v1",
        wall_seconds=time.monotonic() - started,
    )
    args.output.joinpath("qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
