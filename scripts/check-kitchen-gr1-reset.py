"""Measure base displacement during native humanoid reset and no-action settling."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json


def use_integrator(env, profile):
    import mujoco

    factory = env._native_factory()
    value = {"implicit": mujoco.mjtIntegrator.mjINT_IMPLICIT,
             "implicitfast": mujoco.mjtIntegrator.mjINT_IMPLICITFAST}[profile]

    def make(**kwargs):
        native = factory(**kwargs)
        initialize = native._initialize_sim

        def initialize_with_profile(*args, **options):
            result = initialize(*args, **options)
            native.sim.model.opt.integrator = value
            return result

        native._initialize_sim = initialize_with_profile
        return native

    env._native_factory = lambda: make


def trace_reset(env):
    """Instrument instance-local settling without commanding a different pose."""
    factory = env._native_factory()
    samples = []

    def make(**kwargs):
        native = factory(**kwargs)
        base = native._pre_action
        reset = native._reset_internal
        ticks = 0

        def measure_pre_action(action, policy_step=False):
            nonlocal ticks
            if ticks in (0, 1, 5, 10, 25, 50, 100, 200, 249):
                controller = native.robots[0].part_controllers["base"]
                pos, _ = controller.get_base_pose()
                model, data = native.sim.model, native.sim.data
                contacts = []
                for contact in data.contact[:data.ncon]:
                    names = [model.geom_id2name(i) or "" for i in (contact.geom1, contact.geom2)]
                    if sum(name.startswith(("robot0_", "mobilebase0_", "gripper0_")) for name in names) == 1:
                        contacts.append({"geoms": names, "distance_m": float(contact.dist)})
                samples.append({"tick": ticks, "position_m": pos.tolist(), "contacts": contacts[:16],
                                "slide_q": data.qpos[controller.qpos_index].tolist(),
                                "slide_velocity": data.qvel[controller.qvel_index].tolist()})
            ticks += 1
            return base(action, policy_step)

        def instrument_reset(*args, **kwargs):
            nonlocal ticks
            ticks = 0
            native._pre_action = measure_pre_action
            try:
                return reset(*args, **kwargs)
            finally:
                native._pre_action = base

        native._reset_internal = instrument_reset
        return native

    env._native_factory = lambda: make
    return samples


def use_stand_off(env, distance):
    factory = env._native_factory()

    def make(**kwargs):
        native = factory(**kwargs)
        reset = native._reset_internal

        def reset_with_offset(*args, **kwargs):
            anchor = native.init_robot_base_pos_anchor
            point = np.asarray(anchor).copy()
            outward = point[:2] - np.asarray(native.microwave.pos)[:2]
            point[:2] += distance * outward / max(np.linalg.norm(outward), 1e-6)
            native.init_robot_base_pos_anchor = point
            try:
                return reset(*args, **kwargs)
            finally:
                native.init_robot_base_pos_anchor = anchor

        native._reset_internal = reset_with_offset
        return native

    env._native_factory = lambda: make


def use_tucked_idle_arm(env):
    factory = env._native_factory()

    def make(**kwargs):
        native = factory(**kwargs)
        setup = native._setup_references

        def setup_pose(*args, **kwargs):
            setup(*args, **kwargs)
            robot = native.robots[0]
            posture = np.asarray(robot.init_qpos).copy()
            positions = list(robot._ref_joint_pos_indexes)
            for name, angle in (("l_shoulder_pitch", .14), ("l_shoulder_roll", .16), ("l_elbow_pitch", -.38)):
                joint = f"{robot.robot_model.naming_prefix}{name}"
                address = native.sim.model.get_joint_qpos_addr(joint)
                low, high = native.sim.model.jnt_range[native.sim.model.joint_name2id(joint)]
                if not low <= angle <= high:
                    raise ValueError(f"Measured rest position is outside the native limits for {joint}")
                posture[positions.index(address)] = angle
            robot.init_qpos = posture

        native._setup_references = setup_pose
        return native

    env._native_factory = lambda: make


def use_settle_servo(env):
    from robocasa.utils.env_utils import detect_robot_collision

    factory = env._native_factory()

    def make(**kwargs):
        native = factory(**kwargs)
        reset = native._reset_internal

        def controlled_reset(*args, **kwargs):
            before = native._pre_action
            target = None
            ticks = 0

            def action_with_hold(action, policy_step=False):
                nonlocal target, ticks
                robot = native.robots[0]
                if target is None or ticks % 10 == 0:
                    pos, frame = robot.part_controllers["base"].get_base_pose()
                    if target is None:
                        target = pos.copy(), frame[:, 0].copy()
                    if not detect_robot_collision(native):
                        delta = frame.T @ (target[0] - pos)
                        yaw = np.arctan2(np.cross(frame[:, 0], target[1])[2], frame[:, 0] @ target[1])
                        action = robot.composite_controller.create_action_vector({
                            "base": [*np.clip(4.0 * delta[:2], -.32, .32), np.clip(2.0 * yaw, -.35, .35)],
                        })
                    policy_step = True
                ticks += 1
                return before(action, policy_step)

            native._pre_action = action_with_hold
            try:
                return reset(*args, **kwargs)
            finally:
                native._pre_action = before

        native._reset_internal = controlled_reset
        return native

    env._native_factory = lambda: make


def measure(raw, seed, *, quiet, integrator, trace=False, stand_off=0.0, tucked=False, servo=False):
    config = TaskConfig.from_dict(raw)
    kwargs = {**config.kwargs, **({"initialization_noise": None} if quiet else {})}
    env = make_environment(replace(config, kwargs=kwargs, cameras=()))
    try:
        if integrator != "stock":
            use_integrator(env, integrator)
        if stand_off:
            use_stand_off(env, stand_off)
        if tucked:
            use_tucked_idle_arm(env)
        if servo:
            use_settle_servo(env)
        samples = trace_reset(env) if trace else []
        env.reset(seed)
        native = env.env
        controller = native.robots[0].part_controllers["base"]
        intended = np.array(native.init_robot_base_pos)
        actual, orientation = controller.get_base_pose()
        actual, orientation = actual.copy(), orientation.copy()
        for _ in range(12):
            env.step(np.zeros(len(env.spec.action_names)))
        after, _ = controller.get_base_pose()
        return {"configured_spawn_m": intended.tolist(), "actual_reset_m": actual.tolist(),
                "experimental_stand_off_m": stand_off,
                "tucked_idle_arm": tucked,
                "settle_pose_servo": servo,
                "post_zero_actions_m": after.tolist(), "reset_axes": orientation.tolist(),
                "horizontal_spawn_error_m": float(np.linalg.norm((actual - intended)[:2])),
                "horizontal_post_reset_drift_m": float(np.linalg.norm((after - actual)[:2])),
                "effective_integrator": int(native.sim.model.opt.integrator),
                "sampled_objects": [str(row["info"].get("mjcf_path", "")) for row in native.object_cfgs],
                **({"settling_trace": samples} if trace else {})}
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--integrator", default="stock", choices=("stock", "implicit", "implicitfast"))
    parser.add_argument("--trace-settle", action="store_true")
    parser.add_argument("--stand-off", type=float, default=0.0,
                        help="Diagnostic-only anchor shift away from the microwave, in meters")
    parser.add_argument("--tucked-idle-arm", action="store_true")
    parser.add_argument("--settle-pose-servo", action="store_true")
    args = parser.parse_args()
    if not 0.0 <= args.stand_off <= 1.0:
        parser.error("Stand-off distance must be between 0 and 1 meter")
    plan = json.loads(args.plan.read_text())
    rows = []
    for group in plan["groups"]:
        config = group["config"]
        if config["robots"] != ["GR1FloatingBody"] or config["task"] != "TurnOnMicrowave":
            continue
        for quiet in (False, True):
            measured = measure(config, plan["suite"]["seeds"][0], quiet=quiet, integrator=args.integrator,
                               trace=args.trace_settle, stand_off=args.stand_off, tucked=args.tucked_idle_arm,
                               servo=args.settle_pose_servo)
            row = {"group": group["id"], "quiet_initialization": quiet, **measured}
            print(json.dumps(row), flush=True)
            rows.append(row)
    if not rows:
        raise ValueError("Need a GR1 kitchen group with the microwave objective")
    write_json(args.output, {"scope": "Instance-only physical reset diagnostics, not task wins",
                             "integrator": args.integrator, "results": rows})


if __name__ == "__main__":
    main()
