"""Experimental continuous native toy cleanup in the authored living room.

One initial reset, a declared preset-open chest and privileged scripted control.
Every pickup, carry and release uses native robot actuators. The live payload
remains independent dynamics. This driver is separate from the single-toy SDK
profile and establishes neither learned competence nor storage-opening skill.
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

from .domestic_model import ROOMS
from .household_ik import solve_pose
from .household_mobile_env import Measurements, make_native
from .household_mobile_navigation import PoseChecker, base_action, plan_base_route, wrap_angle

ASSETS = ("toy-car", "toy-train", "building-block", "play-ball", "robot-toy", "teddy")
SPECS = {p["id"]: p for p in ROOMS["living-room"]["props"]}
# Object XY, receiving base XY/heading, and intended release gap above the floor.
SLOTS = {
    "toy-car": (-2.10, 0.62, -2.00, -0.11, math.pi / 2, 0.08),
    "toy-train": (-1.59, 0.32, -1.72, -0.11, math.pi / 2, 0.04),
    "building-block": (-1.86, 0.25, -1.86, -0.11, math.pi / 2, 0.04),
    "play-ball": (-1.86, 0.50, -1.86, -0.11, math.pi / 2, 0.04),
    "robot-toy": (-1.59, 0.65, -1.18, 0.65, math.pi, 0.04),
    "teddy": (-2.13, 0.30, -1.98, -0.11, math.pi / 2, 0.04),
}


class ChestMeasurements(Measurements):
    """Reuse the mobile contact/lift checks with the physical chest receiver."""

    def __init__(self, env, asset):
        if asset not in ASSETS:
            raise ValueError("Choose one of the six floor toys")
        super().__init__(env, asset)
        self.receiver = self.model.geom("toy_chest_floor").id
        wall = self.model.geom("toy_chest_end_1").id
        self.rim_height = float(self.model.geom_pos[wall, 2] + self.model.geom_size[wall, 2])

    def evidence(self):
        sample = super().evidence()
        lo, hi = np.asarray(sample["receiver_bounds_m"])
        half = self.model.geom_size[self.receiver]
        sample["inside"] = bool(
            np.all(lo[:2] > -half[:2] + 0.02)
            and np.all(hi[:2] < half[:2] - 0.02)
            and lo[2] > half[2] - 0.006
            and hi[2] < self.rim_height - self.model.geom_pos[self.receiver, 2] + 0.015
        )
        return sample


def initialize_cleanup(native, seed):
    """Reset once and preset the lid before any control; never an opening result."""
    native.household_seed = seed
    native.reset()
    model, data = native.sim.model._model, native.sim.data._data
    if data.time != 0:
        raise RuntimeError("Initialize cleanup only at native reset")
    lid = model.joint("toy-chest_joint")
    data.qpos[lid.qposadr[0]] = lid.range[1] * 0.97
    native.sim.forward()
    native.household = ChestMeasurements(native, "toy-car")
    native._observables["mobile_household_state"].update(0, native._obs_cache, force=True)


class CleanupController:
    """Scripted native actions with checked scratch plans and physical outcomes."""

    def __init__(self, native, *, trace=None, receipt=None):
        self.trace = [] if trace is None else trace
        self.receipt = {"results": []} if receipt is None else receipt
        self.env = native
        self.robot = native.robots[0]
        self.model, self.data = native.sim.model._model, native.sim.data._data
        ids = [
            self.model.joint(n).id for n in self.robot.robot_model.joints if n.startswith("robot0_")
        ]
        self.qids = self.model.jnt_qposadr[ids]
        self.dofs = self.model.jnt_dofadr[ids]
        self.limits = self.model.jnt_range[ids]
        self.site = self.robot.eef_site_id["right"]
        self.meters = {}
        self.asset = None
        self.routes = []

    def target(self, asset):
        before = self.data.qpos.copy(), self.data.qvel.copy(), float(self.data.time)
        self.asset = asset
        self.env.household = ChestMeasurements(self.env, asset)
        self.meters[asset] = self.env.household
        if not (
            np.array_equal(before[0], self.data.qpos)
            and np.array_equal(before[1], self.data.qvel)
            and before[2] == self.data.time
        ):
            raise RuntimeError("Measurement change altered native physics")

    def sample(self, stage):
        return {"asset": self.asset, "stage": stage, **self.env.household.evidence()}

    def step(self, goal, grip=-1.0, base=(0.0, 0.0, 0.0), stage="hold"):
        delta = (np.asarray(goal) - self.data.qpos[self.qids]) / 0.12
        delta /= max(1.0, float(np.max(abs(delta))) / 0.3)
        action = self.robot.composite_controller.create_action_vector(
            {
                "right": delta,
                "right_gripper": [grip],
                "base": base,
                "torso": [0.0],
                "base_mode": 0.0,
            }
        )
        submitted = action.copy()
        before = float(self.data.time)
        self.env.step(action)
        if self.data.time - before <= 0.046:
            raise RuntimeError("Native clock reset or skipped")
        if any(
            self.data.warning[w].number
            for w in (
                mujoco.mjtWarning.mjWARN_BADQPOS,
                mujoco.mjtWarning.mjWARN_BADQVEL,
                mujoco.mjtWarning.mjWARN_BADQACC,
                mujoco.mjtWarning.mjWARN_BADCTRL,
                mujoco.mjtWarning.mjWARN_CONTACTFULL,
                mujoco.mjtWarning.mjWARN_CNSTRFULL,
            )
        ):
            raise RuntimeError("Invalid native physics")
        if np.any(self.data.xfrc_applied) or np.any(self.data.qfrc_applied):
            raise RuntimeError("External assistance forbidden")
        sample = self.sample(stage)
        self.trace.append(
            {
                "action": submitted.tolist(),
                "qpos": self.data.qpos.tolist(),
                "qvel": self.data.qvel.tolist(),
                **sample,
            }
        )
        if not self.env.household.valid:
            raise RuntimeError("Native task collision or floor failure: " + json.dumps(sample))
        if len(self.trace) > 22000:
            raise RuntimeError("Study control budget exhausted")

    def sweep(self, goal, held=False, start=None):
        model, data = self.model, self.data
        scratch = mujoco.MjData(model)
        original = data.qpos.copy() if start is None else start.copy()
        target = self.env.household.target
        geoms = self.env.household.geoms
        # Establish only the actual, current hand/object contact relation. It is
        # used on scratch data; the live payload remains independent dynamics.
        R = data.site_xmat[self.site].reshape(3, 3)
        relative_R = R.T @ data.xmat[target].reshape(3, 3)
        relative_p = R.T @ (data.xipos[target] - data.site_xpos[self.site])
        target_q = int(model.jnt_qposadr[model.body_jntadr[target]])
        for fraction in np.linspace(0, 1, 25):
            scratch.qpos[:] = original
            scratch.qpos[self.qids] = (
                original[self.qids] * (1 - fraction) + np.asarray(goal) * fraction
            )
            mujoco.mj_kinematics(model, scratch)
            if held:
                rotation = scratch.site_xmat[self.site].reshape(3, 3)
                body_R = rotation @ relative_R
                com = scratch.site_xpos[self.site] + rotation @ relative_p
                scratch.qpos[target_q : target_q + 3] = com - body_R @ model.body_ipos[target]
                mujoco.mju_mat2Quat(scratch.qpos[target_q + 3 : target_q + 7], body_R.ravel())
                mujoco.mj_kinematics(model, scratch)
            mujoco.mj_collision(model, scratch)
            for c in scratch.contact[: scratch.ncon]:
                a, b = int(c.geom1), int(c.geom2)
                names = [model.geom(g).name or "" for g in (a, b)]
                robots = [n.startswith(("robot0_", "gripper0_", "mobilebase0_")) for n in names]
                if not any(robots) and not (held and (a in geoms or b in geoms)):
                    continue
                if (a in geoms or b in geoms) and any(n.startswith("gripper0_") for n in names):
                    continue
                if sum(robots) == 1:
                    other = b if robots[0] else a
                    robot_geom = a if robots[0] else b
                    if other == self.env.household.floor and (
                        model.geom(robot_geom).name or ""
                    ).startswith("mobilebase0_"):
                        continue
                if c.dist < (-0.004 if all(robots) else -0.003):
                    return False, {
                        "geoms": names,
                        "distance_m": float(c.dist),
                        "fraction": float(fraction),
                    }
        return True, None

    def move(self, goal, grip, stage, held=False, checked=True):
        if checked:
            valid, why = self.sweep(goal, held=held)
            if not valid:
                raise RuntimeError("Arm sweep blocked " + stage + ": " + str(why))
        for tick in range(400):
            self.step(goal, grip, stage=stage)
            if tick >= 25 and np.max(abs(np.asarray(goal) - self.data.qpos[self.qids])) < 0.025:
                break
        if np.max(abs(np.asarray(goal) - self.data.qpos[self.qids])) >= 0.025:
            raise RuntimeError("Arm waypoint timed out: " + stage)

    def stow(self):
        initial = np.asarray(self.robot.robot_model.init_qpos).copy()
        for turn in (0.0, 0.77, -0.6, 1.2, -1.2):
            goal = initial.copy()
            goal[0] += turn
            if self.sweep(goal)[0]:
                self.move(goal, -1.0, "stow")
                return
        raise RuntimeError("No checked empty-hand stow path")

    def navigate(self, destination, held, stage):
        qpos = self.data.qpos.copy()
        plan = plan_base_route(self.env, destination, attached=held)
        if not np.array_equal(qpos, self.data.qpos):
            raise RuntimeError("Planner altered live state")
        self.routes.append({"asset": self.asset, "stage": stage, **plan})
        route = plan["route"][1:]
        index = 0
        hold = self.data.qpos[self.qids].copy()
        lost = 0
        for tick in range(1600):
            waypoint = route[index]
            commands = base_action(self.env, waypoint)
            self.step(hold, 1.0 if held else -1.0, base=commands, stage=stage)
            if held:
                lost = lost + 1 if not all(self.env.household.evidence()["gripper_contacts"]) else 0
                if lost > 10:
                    raise RuntimeError("Opposing pad contact lost during transport: " + self.asset)
            rotation = self.data.site_xmat[self.env.household.base_site].reshape(3, 3)
            heading = math.atan2(rotation[1, 0], rotation[0, 0])
            if (
                np.linalg.norm(
                    np.asarray(waypoint[:2]) - self.data.site_xpos[self.env.household.base_site, :2]
                )
                < 0.006
                and abs(wrap_angle(waypoint[2] - heading)) < 0.008
            ):
                index += 1
                if index == len(route):
                    break
        if index != len(route):
            raise RuntimeError("Base route timed out: " + stage)
        hold = self.data.qpos[self.qids].copy()
        for _ in range(20):
            self.step(hold, 1.0 if held else -1.0, stage=stage + "-stop")

    def grip_geometry(self):
        data = self.data
        R = data.site_xmat[self.site].reshape(3, 3)
        centres = [np.mean([data.geom_xpos[g] for g in p], axis=0) for p in self.env.household.pads]
        axis = R.T @ (centres[1] - centres[0])
        axis /= np.linalg.norm(axis)
        y = np.cross([0.0, 0, 1.0], axis)
        y /= np.linalg.norm(y)
        local = np.column_stack((axis, y, np.cross(axis, y)))
        offset = R.T @ (np.mean(centres, axis=0) - data.site_xpos[self.site])
        return local, offset

    def pick_plan(self, qpos):
        data, model = self.data, self.model
        target = self.env.household.target
        body = data.xpos[target]
        body_R = data.xmat[target].reshape(3, 3)
        kind = SPECS[self.asset]["kind"]
        local, offset = self.grip_geometry()
        forward = np.array([0.0, 0, -1.0])
        axes = [np.array([1.0, 0, 0]), np.array([0.0, 1, 0])]
        if kind in ("toy-car", "toy-train"):
            point = body + body_R @ [-0.018, 0, 0.18]
            axes = [body_R @ x for x in axes]
        elif kind == "ball":
            point = body + body_R @ [0, 0, 0.225]
            axes = [body_R @ [0, 1.0, 0]]
        elif kind == "block":
            point = body + body_R @ [0, 0, 2 * SPECS[self.asset]["half"][2] + 0.030]
        elif kind == "toy-robot":
            point = body + body_R @ [0, 0, 0.275]
            axes = [body_R @ [1.0, 0, 0], body_R @ [0.0, 1, 0]]
        elif kind == "teddy":
            point = body + body_R @ [-0.105, 0, 0.19]
            axes = [body_R @ [0.0, 1, 0]]
            forward = body_R @ (np.array([1.0, 0, -1.0]) / math.sqrt(2))
        else:
            raise ValueError("Unsupported study asset")
        choices = []
        for axis in axes:
            for sign in (1.0, -1.0):
                closing = sign * axis
                rotation = np.column_stack((closing, np.cross(forward, closing), forward)) @ local.T
                grasp = point - rotation @ offset
                source = qpos.copy()
                plans = []
                for label, position in [
                    ("approach", grasp - forward * 0.14),
                    ("insert", grasp),
                    ("lift", grasp + [0, 0, 0.65]),
                ]:
                    solved = solve_pose(
                        model,
                        source,
                        self.qids,
                        self.dofs,
                        self.limits,
                        self.site,
                        position,
                        rotation,
                        iterations=500,
                    )
                    plans.append({"stage": label, **solved})
                    source[self.qids] = solved["joints_rad"]
                if all(
                    p["position_error_m"] < 0.006
                    and p["orientation_error_rad"] < 0.05
                    and p["collision_cost"] < 0.25
                    for p in plans
                ):
                    choices.append(
                        {
                            "cost": sum(p["cost"] for p in plans),
                            "rotation": rotation.tolist(),
                            "plans": plans,
                        }
                    )
        return min(choices, key=lambda c: c["cost"]) if choices else None

    def source_pose(self):
        target = self.data.xpos[self.env.household.target, :2].copy()
        checker = PoseChecker(self.env, attached=False)
        failures = []
        for distance in (0.46, 0.52, 0.58, 0.64):
            for heading in (
                math.pi / 4,
                0.0,
                math.pi / 2,
                math.pi,
                3 * math.pi / 4,
                -math.pi / 4,
                -math.pi / 2,
            ):
                point = np.r_[
                    target - distance * np.array([math.cos(heading), math.sin(heading)]), heading
                ]
                if not checker.valid(point):
                    continue
                plan = self.pick_plan(checker.data.qpos.copy())
                if plan is None:
                    continue
                try:
                    self.navigate(point, False, "navigate-source")
                except ValueError as exc:
                    failures.append(str(exc))
                    continue
                self.target(self.asset)
                plan = self.pick_plan(self.data.qpos.copy())
                if plan is not None:
                    return point, plan
        raise RuntimeError("No reachable collision-checked source setup: " + str(failures[-2:]))

    def deliver(self, asset):
        self.target(asset)
        self.stow()
        hold = self.data.qpos[self.qids].copy()
        for _ in range(20):
            self.step(hold, -1.0, stage="prepare")
        pose, plan = self.source_pose()
        print("source", asset, pose.tolist(), flush=True)
        for point in plan["plans"]:
            if point["stage"] == "lift":
                hold = self.data.qpos[self.qids].copy()
                for _ in range(30):
                    self.step(hold, 1.0, stage="close")
            self.move(
                point["joints_rad"],
                1.0 if point["stage"] == "lift" else -1.0,
                point["stage"],
                held=point["stage"] == "lift",
            )
        hold = self.data.qpos[self.qids].copy()
        for _ in range(20):
            self.step(hold, 1.0, stage="settle-grasp")
        if not self.env.household.ever_lifted:
            raise RuntimeError("Actual contact and unsupported lift did not qualify")
        slot = SLOTS[asset]
        self.navigate(slot[2:5], True, "navigate-chest")
        target = self.env.household.target
        model, data = self.model, self.data
        free_yaw = SPECS[asset]["kind"] in ("block", "ball", "toy-robot", "teddy")
        body_R = data.xmat[target].reshape(3, 3)
        angle = (
            math.atan2(body_R[1, 0], body_R[0, 0])
            if free_yaw
            else slot[4]
            if SPECS[asset]["kind"] in ("toy-robot", "teddy")
            else 0.0
        )
        desired_body = np.array(
            [
                [math.cos(angle), -math.sin(angle), 0.0],
                [math.sin(angle), math.cos(angle), 0.0],
                [0.0, 0.0, 1.0],
            ]
        )
        temporary = mujoco.MjData(model)
        temporary.qpos[:] = data.qpos
        q = int(model.jnt_qposadr[model.body_jntadr[target]])
        temporary.qpos[q : q + 3] = -desired_body @ model.body_ipos[target]
        mujoco.mju_mat2Quat(temporary.qpos[q + 3 : q + 7], desired_body.ravel())
        mujoco.mj_kinematics(model, temporary)
        fake = copy.copy(self.env.household)
        fake.data = temporary
        height = -float(fake.bounds()[0][2])
        floor = self.env.household.receiver
        drop = data.geom_xpos[floor, 2] + model.geom_size[floor, 2] + height + slot[5]
        above = max(0.78, 0.51 + height + 0.12)
        above_joints = None
        points = [above] + list(
            np.linspace(above - 0.04, drop, math.ceil((above - 0.04 - drop) / 0.04) + 1)
        )
        for index, z in enumerate(points):
            # A native slip near the receiving floor can finish the placement
            # before the planned descent ends. Do not invent an attachment or
            # chase an object that is already released and stably supported.
            arrived = self.env.household.evidence()
            if (
                index > 0
                and arrived["inside"]
                and arrived["receiver_floor_supported"]
                and arrived["released"]
                and arrived["speed_m_s"] < 0.05
            ):
                self.receipt.setdefault("early_floor_arrivals", []).append(
                    {"asset": asset, "waypoint": index, "sample": arrived}
                )
                break
            if free_yaw:
                body_R = data.xmat[target].reshape(3, 3)
                angle = math.atan2(body_R[1, 0], body_R[0, 0])
                desired_body = np.array(
                    [
                        [math.cos(angle), -math.sin(angle), 0.0],
                        [math.sin(angle), math.cos(angle), 0.0],
                        [0.0, 0.0, 1.0],
                    ]
                )
            R = data.site_xmat[self.site].reshape(3, 3)
            relative_R = R.T @ data.xmat[target].reshape(3, 3)
            desired = desired_body @ relative_R.T
            offset = R.T @ (data.xipos[target] - data.site_xpos[self.site])
            planning = copy.copy(model)
            for g in self.env.household.geoms:
                planning.geom_contype[g] = planning.geom_conaffinity[g] = 0

            def candidate(yaw_delta):
                turn = np.array(
                    [
                        [math.cos(yaw_delta), -math.sin(yaw_delta), 0.0],
                        [math.sin(yaw_delta), math.cos(yaw_delta), 0.0],
                        [0.0, 0.0, 1.0],
                    ]
                )
                orientation = turn @ desired
                location = np.array([slot[0], slot[1], z]) - orientation @ offset
                proposed = solve_pose(
                    planning,
                    data.qpos.copy(),
                    self.qids,
                    self.dofs,
                    self.limits,
                    self.site,
                    location,
                    orientation,
                    iterations=600,
                )
                valid = (
                    proposed["position_error_m"] <= 0.008
                    and proposed["orientation_error_rad"] <= 0.06
                    and proposed["collision_cost"] <= 0.25
                )
                clear, collision = (
                    self.sweep(proposed["joints_rad"], held=True) if valid else (False, None)
                )
                return proposed, valid and clear, collision

            solved, feasible, collision = candidate(0.0)
            if not feasible:
                sample = self.env.household.evidence()
                lo, hi = np.asarray(sample["receiver_bounds_m"])
                half = model.geom_size[floor]
                gap = float(lo[2] - half[2])
                horizontal = bool(
                    np.all(lo[:2] > -half[:2] + 0.02) and np.all(hi[:2] < half[:2] - 0.02)
                )
                if index > 0 and horizontal and 0 < gap <= 0.15:
                    self.receipt.setdefault("bounded_release", []).append(
                        {
                            "asset": asset,
                            "gap_m": gap,
                            "reason": "Further descent has no checked IK pose",
                            "rejected_plan": solved,
                            "sweep_collision": collision,
                        }
                    )
                    break
                if free_yaw:
                    for delta in (
                        -math.pi / 8,
                        math.pi / 8,
                        -math.pi / 4,
                        math.pi / 4,
                        -3 * math.pi / 8,
                        3 * math.pi / 8,
                        -math.pi / 2,
                        math.pi / 2,
                    ):
                        alternative, clear, why = candidate(delta)
                        if clear:
                            solved, feasible = alternative, True
                            self.receipt.setdefault("placement_yaw_adjustments", []).append(
                                {
                                    "asset": asset,
                                    "waypoint": index,
                                    "yaw_delta_rad": delta,
                                    "initial_sweep_collision": collision,
                                }
                            )
                            break
                if not feasible:
                    raise RuntimeError(
                        "Delivery has no checked pose: "
                        + json.dumps({"ik": solved, "sweep_collision": collision})
                    )
            self.move(solved["joints_rad"], 1.0, "place-" + str(index), held=True)
            if index == 0:
                above_joints = np.asarray(solved["joints_rad"])
        hold = data.qpos[self.qids].copy()
        for _ in range(30):
            self.step(hold, -1.0, stage="release")
        self.move(above_joints, -1.0, "retreat", checked=True)
        for _ in range(30):
            self.step(above_joints, -1.0, stage="settle-placement")
        sample = self.env.household.evidence()
        passed = bool(self.env.household.success)
        result = {
            "asset": asset,
            "passed": passed,
            "time_s": float(data.time),
            "sample": sample,
            "grasp_ticks": self.env.household.grasp_ticks,
            "ever_lifted": self.env.household.ever_lifted,
            "ever_transported": self.env.household.ever_transported,
            "place_ticks": self.env.household.place_ticks,
            "source_pose": pose.tolist(),
            "slot": slot,
        }
        self.receipt["results"].append(result)
        print("delivered", asset, passed, "steps", len(self.trace), flush=True)
        if not passed:
            raise RuntimeError("Physical released placement did not qualify: " + json.dumps(sample))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=4101)
    parser.add_argument(
        "--limit",
        type=int,
        choices=range(1, 7),
        default=6,
        help="Run the first N toys in the declared cleanup order",
    )
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parent
    names = (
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
    )
    hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}
    for name in names:
        destination = args.output / "sources" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, destination)
    started = time.monotonic()
    native = None
    trace = []
    assets = ASSETS[: args.limit]
    receipt = dict(
        scope=__doc__,
        assets=assets,
        seed=args.seed,
        lid_initialization="preset open; no opening credit",
        native_resets_between_tasks=0,
        initial_native_resets=1,
        scripted_privileged_control=True,
        manual_assistance=False,
        seed_variation="car XY only, uniform +/- 0.012 m; other toy starts fixed",
        mujoco_version=mujoco.__version__,
        robosuite_version=robosuite.__version__,
        base_dynamics="actuated planar slide/slide/yaw; no wheel dynamics or tipping",
        results=[],
    )
    try:
        native = make_native(
            asset="toy-car",
            seed=args.seed,
            has_renderer=False,
            has_offscreen_renderer=False,
            use_camera_obs=False,
            control_freq=20,
            horizon=24000,
            ignore_done=True,
        )
        initialize_cleanup(native, args.seed)
        (args.output / "model.xml").write_text(native.model.get_xml())
        study = CleanupController(native, trace=trace, receipt=receipt)
        for asset in assets:
            study.deliver(asset)
        hold = study.data.qpos[study.qids].copy()
        settled = 0
        final = {}
        for _ in range(40):
            study.step(hold, -1.0, stage="global-settle")
            final = {name: meter.evidence() for name, meter in study.meters.items()}
            good = all(
                s["inside"]
                and s["receiver_floor_supported"]
                and s["released"]
                and s["speed_m_s"] < 0.05
                for s in final.values()
            )
            settled = settled + 1 if good else 0
            if settled >= 20:
                break
        receipt.update(
            passed=settled >= 20, global_settled_ticks=settled, final=final, routes=study.routes
        )
    except (Exception, KeyboardInterrupt) as exc:
        receipt.update(
            passed=False,
            error=type(exc).__name__ + ": " + str(exc),
            traceback=traceback.format_exc(),
            planner_diagnostics=getattr(exc, "diagnostics", {}),
        )
    finally:
        if native is not None:
            native.close()
        receipt["source_changed"] = any(
            hashlib.sha256((root / name).read_bytes()).hexdigest() != digest
            for name, digest in hashes.items()
        )
        receipt["passed"] = bool(receipt.get("passed") and not receipt["source_changed"])
        receipt.update(
            source_hashes=hashes, steps=len(trace), wall_seconds=time.monotonic() - started
        )
        (args.output / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
        (args.output / "trace.json").write_text(json.dumps(trace) + "\n")
        print(
            json.dumps(
                {
                    key: value
                    for key, value in receipt.items()
                    if key not in ("traceback", "routes", "final", "results", "source_hashes")
                }
            ),
            flush=True,
        )
    return 0 if receipt["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
