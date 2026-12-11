"""Native car and train delivery feasibility in the full living room.

Scripted privileged-state control from one declared start in one layout. The
Omron model has actuated planar joints; wheel dynamics and base tipping are
not simulated. This probe is separate from offered room tasks and learning.
"""

import argparse
import copy
import hashlib
import json
import math
import shutil
import time
import traceback
from pathlib import Path

import mujoco
import numpy as np
import robosuite

from roboscenario.domestic_model import ROOMS
from roboscenario.household_ik import solve_pose
from roboscenario.household_mobile_env import make_native
from roboscenario.household_mobile_task import revision


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--asset", default="toy-train", choices=("toy-train", "toy-car"))
    parser.add_argument("--seed", type=int, default=4101)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(__file__, args.output / "probe.py")
    source_revision = revision()
    program_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    source_root = Path(__file__).resolve().parent
    for name in (
        "household_mobile_env.py",
        "household_mobile_task.py",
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
        target = args.output / "sources" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_root / name, target)
    spec = next(p for p in ROOMS["living-room"]["props"] if p["id"] == args.asset)
    yaw = np.pi / 4
    stance = np.asarray(spec["pos"], dtype=float).copy()
    stance[:2] -= 0.46 * np.array([np.cos(yaw), np.sin(yaw)])
    stance[2] = 0.0
    env = None
    receipt = {
        "scope": __doc__,
        "asset": args.asset,
        "stance_m": stance.tolist(),
        "robot": "UR5e",
        "gripper": "PandaGripper",
        "mujoco_version": mujoco.__version__,
        "robosuite_version": robosuite.__version__,
        "seed": args.seed,
        "task_revision": source_revision,
        "program_sha256": program_sha,
        "base_controller": "JOINT_VELOCITY_LEGACY",
        "base_model": "OmronMobileBase: actuated planar slide/slide/yaw joints; no wheel dynamics, vertical base motion or tipping",
        "manual_assistance": False,
    }
    trace = []
    started = time.monotonic()
    try:
        env = make_native(
            asset=args.asset,
            seed=args.seed,
            has_renderer=False,
            has_offscreen_renderer=False,
            use_camera_obs=False,
            control_freq=20,
            horizon=2000,
        )
        env.reset()
        robot = env.robots[0]
        model, data = env.sim.model._model, env.sim.data._data
        (args.output / "model.xml").write_text(env.model.get_xml())
        names = [
            n for n in robot.robot_model.joints if n.startswith(robot.robot_model.naming_prefix)
        ]
        ids = [model.joint(n).id for n in names]
        qids = model.jnt_qposadr[ids]
        dofs = model.jnt_dofadr[ids]
        limits = model.jnt_range[ids]
        site = robot.eef_site_id["right"]
        base_site = model.site(robot.robot_model.base.correct_naming("center")).id
        target = env.household.target
        pads, geoms = env.household.pads, env.household.geoms

        def bounds(frame=None):
            return env.household.bounds(frame)

        def low():
            return bounds()[0][2]

        def measure(stage):
            return {"stage": stage, **env.household.evidence()}

        def step(goal, grip=-1.0, base=(0.0, 0.0, 0.0), stage="setup"):
            action = robot.composite_controller.create_action_vector(
                {
                    "right": np.clip((goal - data.qpos[qids]) / 0.12, -0.3, 0.3),
                    "right_gripper": [grip],
                    "base": base,
                    "torso": [0.0],
                    "base_mode": 0.0,
                }
            )
            before = float(data.time)
            submitted = action.copy()
            env.step(action)
            if data.time - before < 0.046 or any(
                data.warning[w].number
                for w in (
                    mujoco.mjtWarning.mjWARN_BADQPOS,
                    mujoco.mjtWarning.mjWARN_BADQVEL,
                    mujoco.mjtWarning.mjWARN_BADQACC,
                    mujoco.mjtWarning.mjWARN_BADCTRL,
                    mujoco.mjtWarning.mjWARN_CONTACTFULL,
                    mujoco.mjtWarning.mjWARN_CNSTRFULL,
                )
            ):
                raise RuntimeError("Invalid native step")
            if np.any(data.xfrc_applied) or np.any(data.qfrc_applied):
                raise RuntimeError("External force assistance forbidden")
            trace.append(
                {
                    "action": submitted.tolist(),
                    "qpos": data.qpos.tolist(),
                    "qvel": data.qvel.tolist(),
                    **measure(stage),
                }
            )

        initial = data.qpos[qids].copy()
        for _ in range(20):
            step(initial)
        receipt["initial"] = measure("initial")
        origin = data.xipos[target].copy()
        initial_low = low()
        qoriginal = data.qpos.copy()
        R = data.site_xmat[site].reshape(3, 3).copy()
        centers = [np.mean([data.geom_xpos[g] for g in p], axis=0) for p in pads]
        across = R.T @ (centers[1] - centers[0])
        across /= np.linalg.norm(across)
        y = np.cross([0.0, 0, 1], across)
        y /= np.linalg.norm(y)
        local = np.column_stack((across, y, np.cross(across, y)))
        offset = R.T @ (np.mean(centers, axis=0) - data.site_xpos[site])
        point = data.xpos[target] + data.xmat[target].reshape(3, 3) @ [-0.018, 0, 0.18]
        candidates = []
        for axis in ([1.0, 0, 0], [0, 1.0, 0]):
            for sign in (1.0, -1.0):
                closing = sign * np.array(axis)
                forward = np.array([0.0, 0, -1.0])
                rotation = np.column_stack((closing, np.cross(forward, closing), forward)) @ local.T
                grasp = point - rotation @ offset
                qs = qoriginal.copy()
                plans = []
                for label, pos in [
                    ("approach", grasp + [0, 0, 0.14]),
                    ("insert", grasp),
                    ("lift", grasp + [0, 0, 0.45]),
                ]:
                    result = solve_pose(
                        model, qs, qids, dofs, limits, site, pos, rotation, iterations=500
                    )
                    plans.append({"stage": label, "site_position_m": pos.tolist(), **result})
                    qs[qids] = result["joints_rad"]
                candidates.append(
                    {
                        "rotation": rotation.tolist(),
                        "plans": plans,
                        "cost": sum(p["cost"] for p in plans),
                    }
                )
        assert np.array_equal(data.qpos, qoriginal)
        receipt["plans"] = candidates
        best = min(candidates, key=lambda c: c["cost"])
        receipt["chosen_plan"] = best
        if any(
            p["position_error_m"] > 0.006
            or p["orientation_error_rad"] > 0.05
            or p["collision_cost"] > 0.25
            for p in best["plans"]
        ):
            raise RuntimeError("No collision-checked reachable three-stage grasp path")
        for p in best["plans"]:
            goal = np.array(p["joints_rad"])
            stage = p["stage"]
            grip = 1.0 if stage == "lift" else -1.0
            if stage == "lift":
                hold = data.qpos[qids].copy()
                for _ in range(30):
                    step(hold, 1.0, stage="close")
            for tick in range(360):
                step(goal, grip, stage=stage)
                if tick >= 25 and max(abs(goal - data.qpos[qids])) < 0.025:
                    break
            if max(abs(goal - data.qpos[qids])) >= 0.025:
                raise RuntimeError("Arm failed to reach " + str(p["stage"]))
            print(json.dumps({"stage": stage, "ticks": tick + 1, **measure(stage)}), flush=True)
        receipt["lift_final"] = measure("lift-final")
        base_initial = data.site_xpos[base_site].copy()
        goal = data.qpos[qids].copy()
        # Keep the chassis below the remaining floor toys on the car route.
        route = (
            [np.array([base_initial[0], -1.95]), np.array([0.10, -1.95]), np.array([0.10, -1.69])]
            if args.asset == "toy-car"
            else [np.array([0.10, -1.69])]
        )
        route_index = 0
        # The model's actual actuated planar-base joints move; no live pose writes.
        for tick in range(600):
            base_R = data.site_xmat[base_site].reshape(3, 3)
            yaw_error = -math.atan2(base_R[1, 0], base_R[0, 0])
            target_xy = route[route_index]
            delta = target_xy - data.site_xpos[base_site, :2]
            local_delta = base_R[:2, :2].T @ delta
            commands = np.where(
                abs(local_delta) > 0.003,
                np.sign(local_delta) * 0.25 + np.clip(3 * local_delta, -0.35, 0.35),
                0.0,
            )
            turn = (
                np.sign(yaw_error) * 0.12 + np.clip(2 * yaw_error, -0.5, 0.5)
                if abs(yaw_error) > 0.008
                else 0.0
            )
            if abs(yaw_error) > 0.04:
                commands[:] = 0.0
            step(goal, 1.0, base=(*commands, turn), stage="carry")
            if np.linalg.norm(delta) < 0.006 and abs(yaw_error) < 0.008:
                route_index += 1
                if route_index == len(route):
                    break
        for _ in range(20):
            step(goal, 1.0, stage="stop")
        receipt["navigation_ticks"] = tick + 1
        receipt["navigation_error_m"] = float(
            np.linalg.norm(target_xy - data.site_xpos[base_site, :2])
        )
        # Restore the object's original world yaw above the basket before descending.
        receipt["transport_final"] = measure("transport-final")
        if receipt["navigation_error_m"] > 0.02:
            raise RuntimeError("Base did not reach delivery stance")
        if not all(receipt["transport_final"]["gripper_contacts"]):
            raise RuntimeError("Physical grasp lost during transport")
        desired_R = np.asarray(best["rotation"])
        receiver = model.geom("woven-basket_floor").id

        def delivery_plan(label, com_height):
            Rnow = data.site_xmat[site].reshape(3, 3)
            com_local = Rnow.T @ (data.xipos[target] - data.site_xpos[site])
            point = data.geom_xpos[receiver].copy()
            point[2] = com_height
            planning_model = copy.copy(model)
            for g in geoms:
                planning_model.geom_contype[g] = 0
                planning_model.geom_conaffinity[g] = 0
            result = solve_pose(
                planning_model,
                data.qpos.copy(),
                qids,
                dofs,
                limits,
                site,
                point - desired_R @ com_local,
                desired_R,
                iterations=600,
            )
            # Verify the swept arm AND held payload on separate native scratch data.
            held_rotation = Rnow.T @ data.xmat[target].reshape(3, 3)
            target_q = model.jnt_qposadr[model.body_jntadr[target]]
            swept = mujoco.MjData(model)
            bad = []
            for fraction in np.linspace(0, 1, 25):
                swept.qpos[:] = data.qpos
                swept.qpos[qids] = (
                    data.qpos[qids] * (1 - fraction) + np.asarray(result["joints_rad"]) * fraction
                )
                mujoco.mj_forward(model, swept)
                eef_R = swept.site_xmat[site].reshape(3, 3)
                body_R = eef_R @ held_rotation
                body_com = swept.site_xpos[site] + eef_R @ com_local
                swept.qpos[target_q : target_q + 3] = body_com - body_R @ model.body_ipos[target]
                mujoco.mju_mat2Quat(swept.qpos[target_q + 3 : target_q + 7], body_R.ravel())
                mujoco.mj_forward(model, swept)
                for contact in swept.contact[: swept.ncon]:
                    a, b = contact.geom1, contact.geom2
                    other = b if a in geoms else a if b in geoms else -1
                    if (
                        other >= 0
                        and other not in geoms
                        and other not in pads[0] | pads[1]
                        and contact.dist < -0.003
                    ):
                        bad.append(
                            {
                                "fraction": float(fraction),
                                "geoms": [model.geom(g).name for g in (a, b)],
                                "penetration_m": -float(contact.dist),
                            }
                        )
            result["payload_sweep_samples"] = 25
            result["payload_sweep_collisions"] = bad
            if bad:
                raise RuntimeError("Held payload delivery path collides: " + str(bad[:2]))
            receipt.setdefault("delivery_plans", []).append({"stage": label, **result})
            if (
                result["position_error_m"] > 0.008
                or result["orientation_error_rad"] > 0.06
                or result["collision_cost"] > 0.25
            ):
                raise RuntimeError("Delivery pose is not collision-checked and reachable: " + label)
            return np.asarray(result["joints_rad"])

        for label, height in [("above-basket", 0.55)] + [
            ("lower-" + str(i), height) for i, height in enumerate(np.linspace(0.50, 0.19, 9))
        ]:
            goal = delivery_plan(label, height)
            for tick in range(240):
                step(goal, 1.0, stage=label)
                if tick >= 25 and max(abs(goal - data.qpos[qids])) < 0.025:
                    break
            if max(abs(goal - data.qpos[qids])) >= 0.025:
                raise RuntimeError("Arm failed to reach " + str(label))
            print(json.dumps({"stage": label, **measure(label)}), flush=True)
        goal = data.qpos[qids].copy()
        for _ in range(30):
            step(goal, -1.0, stage="release")
        goal = np.array(receipt["delivery_plans"][0]["joints_rad"])
        for _ in range(100):
            step(goal, -1.0, stage="retreat")
        receipt["delivery_final"] = measure("delivery-final")
        receipt["base_displacement_m"] = float(
            np.linalg.norm(data.site_xpos[base_site, :2] - base_initial[:2])
        )
        grasp_ticks = lift_ticks = place_ticks = best_grasp = best_lift = best_place = 0
        for t in trace:
            grasp_ticks = grasp_ticks + 1 if all(t["gripper_contacts"]) else 0
            best_grasp = max(best_grasp, grasp_ticks)
            lifted = (
                grasp_ticks >= 4
                and t["position_m"][2] - origin[2] > 0.04
                and t["clearance_m"] - initial_low > 0.035
                and not t["external_support"]
            )
            lift_ticks = lift_ticks + 1 if lifted else 0
            best_lift = max(best_lift, lift_ticks)
            placed = (
                best_lift >= 8
                and t["inside"]
                and t["receiver_floor_supported"]
                and t["released"]
                and t["speed_m_s"] < 0.05
            )
            place_ticks = place_ticks + 1 if placed else 0
            best_place = max(best_place, place_ticks)
        receipt.update(
            grasp_ticks=best_grasp,
            lift_ticks=best_lift,
            grasp_passed=best_grasp >= 4,
            lift_passed=best_lift >= 8,
            carry_retained=all(receipt["transport_final"]["gripper_contacts"])
            and not receipt["transport_final"]["external_support"],
            placement_passed=best_place >= 20,
            placement_ticks=best_place,
            robot_room_penetrations=sum(bool(t["robot_room_penetration"]) for t in trace),
            robot_self_penetrations=sum(bool(t["robot_self_penetration"]) for t in trace),
            base_floor_violations=sum(not t["base_inside_floor"] for t in trace),
            external_forces_zero=True,
            physics_valid=True,
        )
    except (Exception, KeyboardInterrupt) as exc:
        receipt.update(error=type(exc).__name__ + ": " + str(exc), traceback=traceback.format_exc())
    finally:
        if env is not None:
            env.close()
        receipt["source_changed"] = (
            revision() != source_revision
            or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != program_sha
        )
        receipt["passed"] = bool(
            not receipt.get("error")
            and not receipt["source_changed"]
            and receipt.get("physics_valid")
            and receipt.get("grasp_passed")
            and receipt.get("lift_passed")
            and receipt.get("placement_passed")
            and receipt.get("carry_retained")
            and receipt.get("base_displacement_m", 0) > 0.5
            and not receipt.get("robot_room_penetrations", 1)
            and not receipt.get("robot_self_penetrations", 1)
            and not receipt.get("base_floor_violations", 1)
        )
        receipt["wall_seconds"] = time.monotonic() - started
        receipt["steps"] = len(trace)
        (args.output / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
        (args.output / "trace.json").write_text(json.dumps(trace) + "\n")
        print(
            json.dumps(
                {
                    k: receipt[k]
                    for k in (
                        "seed",
                        "passed",
                        "steps",
                        "wall_seconds",
                        "error",
                        "grasp_passed",
                        "lift_passed",
                        "placement_passed",
                        "base_displacement_m",
                        "robot_room_penetrations",
                        "robot_self_penetrations",
                        "base_floor_violations",
                    )
                    if k in receipt
                }
            ),
            flush=True,
        )
    return 0 if receipt["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
