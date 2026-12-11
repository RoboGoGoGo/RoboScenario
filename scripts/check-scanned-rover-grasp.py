"""Qualify an original scanned toy in the furnished rover room; no recording.

The separate candidate profile preserves the original room/task recipe. All
motion goes through native actuators. The paired control replays joint targets
only in RAM with open fingers and requires an identical native starting state.
"""

import argparse
import copy
import json
import runpy
from pathlib import Path

import mujoco
import numpy as np
import robosuite

from roboscenario.household_cameras import FRONT_CAMERA, install_front_camera
from roboscenario.household_mobile_env import make_native
from roboscenario.scanned_room_detail import scanned_toy_room_xml

ContactCheck = runpy.run_path(str(Path(__file__).with_name("check-scanned-toy-grasp.py")))[
    "ContactCheck"
]


def make_scene(asset, seed, *, source_pillows=False):
    env = make_native(
        asset=asset,
        seed=seed,
        has_renderer=False,
        has_offscreen_renderer=False,
        use_camera_obs=False,
        control_freq=20,
        horizon=10000,
        ignore_done=True,
        load_model_on_init=False,
    )
    env.set_xml_processor(install_front_camera)
    env.set_xml_processor(lambda xml: scanned_toy_room_xml(xml, source_pillows=source_pillows))
    env.reset()
    # This isolated check uses absolute references through the same native
    # controller. The live view's manual-control binding is unchanged.
    env.robots[0].composite_controller.part_controllers["right"].input_type = "absolute"
    return env


def report(**values):
    print(json.dumps(dict(**values, recording=False)), flush=True)


def snapshot(check, folder, name):
    if folder is None:
        return
    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    qpos, qvel, time = check.data.qpos.copy(), check.data.qvel.copy(), check.data.time
    options = mujoco.MjvOption()
    options.geomgroup[0] = options.geomgroup[3] = 0
    options.sitegroup[:] = 0
    with mujoco.Renderer(check.model, height=480, width=640) as renderer:
        for camera in ("play", FRONT_CAMERA, "robot0_eye_in_hand"):
            renderer.update_scene(check.data, camera=camera, scene_option=options)
            Image.fromarray(renderer.render()).save(folder / f"{name}-{camera}.png")
    np.testing.assert_array_equal(qpos, check.data.qpos)
    np.testing.assert_array_equal(qvel, check.data.qvel)
    assert time == check.data.time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", choices=("toy-car", "toy-train"), default="toy-car")
    parser.add_argument("--seed", type=int, default=4101)
    parser.add_argument("--images", type=Path)
    parser.add_argument("--source-pillows", action="store_true")
    args = parser.parse_args()
    report(runtime={"mujoco": mujoco.__version__, "robosuite": robosuite.__version__})
    env = make_scene(args.asset, args.seed, source_pillows=args.source_pillows)
    check = ContactCheck(env, target=args.asset)
    initial = {key: getattr(check.data, key).copy() for key in ("qpos", "qvel", "ctrl")}
    try:
        report(
            stage="created",
            asset=args.asset,
            mass_kg=float(check.model.body_subtreemass[check.body]),
        )
        check.wait(check.data.qpos[check.qids].copy(), -1, 40)
        baseline = check.evidence()["height_m"]
        candidate, orientation, goals = check.plan()
        report(stage="planned", candidate=candidate)
        for goal in goals:
            check.move(goal, -1, checked=True)
        check.wait(goals[-1], 1, 40)
        report(stage="closed", **check.evidence())
        lift = check.lift(orientation, baseline)
        for _ in range(20):
            check.step(lift, 1)
            evidence = check.evidence()
            assert all(evidence["pads"]) and not evidence["external_supports"], evidence
            assert evidence["height_m"] - baseline > 0.15, evidence
        held = check.evidence()
        report(stage="held", lift_m=held["height_m"] - baseline, **held)
        snapshot(check, args.images, "held")
        check.wait(lift, -1, 80)
        released = check.evidence()
        assert not any(released["pads"]) and released["external_supports"], released
        assert held["height_m"] - released["height_m"] > 0.15
        report(stage="released", **released)
        snapshot(check, args.images, "released")
        references = copy.deepcopy(check.references)
    finally:
        env.close()
    env = make_scene(args.asset, args.seed, source_pillows=args.source_pillows)
    check = ContactCheck(env, target=args.asset)
    try:
        for key, value in initial.items():
            np.testing.assert_array_equal(value, getattr(check.data, key))
        peak = -np.inf
        for joints, _ in references:
            check.step(joints, -1, remember=False)
            peak = max(peak, check.evidence()["height_m"] - baseline)
        assert peak < 0.06, peak
        report(
            passed=True,
            robot="UR5e/Omron/PandaGripper",
            asset=args.asset,
            native_room="living-room",
            exact_initial_state_match=True,
            source_pillows=args.source_pillows,
            open_control_peak_lift_m=peak,
        )
    finally:
        env.close()


if __name__ == "__main__":
    main()
