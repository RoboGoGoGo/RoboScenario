"""Plan storage-handle paths on scratch data and execute native joint actions."""

import numpy as np
from scipy.spatial.transform import Rotation

from .household_ik import pose_cost, solve_pose


def plan_fixture_grip(model, source_data, robot, fixture, goal, *, diagnostics=None):
    """Check approach, operation and retreat before accepting a stationary setup."""
    import mujoco

    data = mujoco.MjData(model)
    data.qpos[:] = source_data.qpos
    gripper = robot.gripper["right"]
    for name in gripper.joints:
        joint = model.joint(name)
        data.qpos[joint.qposadr[0]] = joint.range[np.argmax(abs(joint.range))]
    mujoco.mj_forward(model, data)
    site = model.site(gripper.important_sites["grip_site"]).id
    joint_ids = [model.joint(name).id for name in robot.robot_model.joints]
    qids, dofs = model.jnt_qposadr[joint_ids], model.jnt_dofadr[joint_ids]
    limits = model.jnt_range[joint_ids]
    joint = model.joint(fixture["joint"])
    handle = model.geom(fixture["handle"]).id
    slide = joint.type[0] == mujoco.mjtJoint.mjJNT_SLIDE
    start = float(data.qpos[joint.qposadr[0]])
    end = float(joint.range[0] + (0.92 if goal == "open" else 0.0) * np.diff(joint.range)[0])
    axis, anchor = data.xaxis[joint.id].copy(), data.xanchor[joint.id].copy()
    initial_handle = data.geom_xpos[handle].copy()
    handle_axis = data.geom_xmat[handle].reshape(3, 3)[:, 2]
    surface = -data.xmat[model.body(fixture["body"]).id].reshape(3, 3) @ fixture.get(
        "grasp_normal", [0.0, -1.0, 0]
    )
    pads = [
        np.mean(
            [data.geom_xpos[model.geom(name).id] for name in gripper.important_geoms[key]], axis=0
        )
        for key in ("left_fingerpad", "right_fingerpad")
    ]
    ori = data.site_xmat[site].reshape(3, 3).copy()
    across = ori.T @ (pads[1] - pads[0])
    across /= np.linalg.norm(across)
    y = np.cross([0.0, 0, 1.0], across)
    y /= np.linalg.norm(y)
    local = np.column_stack((across, y, np.cross(across, y)))
    offset = ori.T @ (np.mean(pads, axis=0) - data.site_xpos[site])
    solver = mujoco.MjData(model)
    best = None
    solved_poses = {}

    def blocked():
        for contact in solver.contact[: solver.ncon]:
            if contact.dist >= -0.004:
                continue
            names = [model.geom(g).name or "" for g in (contact.geom1, contact.geom2)]
            is_robot = [n.startswith(("robot0_", "gripper0_")) for n in names]
            if sum(is_robot) == 1:
                other = names[1 if is_robot[0] else 0]
                if other not in ("floor", "robot_station_pedestal"):
                    return True
        return False

    for angle in (0, -30, 30, -60, 60):
        for slope in (0.0, 0.5, 1.0):
            direction = Rotation.from_rotvec(handle_axis * np.deg2rad(angle)).apply(surface)
            approach = direction + [0, 0, -slope]
            approach /= np.linalg.norm(approach)
            closing = np.cross(handle_axis, approach)
            closing /= np.linalg.norm(closing)
            for sign in (1.0, -1.0):
                initial_rotation = (
                    np.column_stack((sign * closing, np.cross(approach, sign * closing), approach))
                    @ local.T
                )
                for follow in (1.0,) if slide else (1.0, 0.5, 0.0):
                    qpos = data.qpos.copy()
                    clearance = data.site_xpos[site] + [0, 0, 0.12]
                    pregrasp = initial_handle - approach * (
                        0.08 if abs(approach[2]) > 0.6 else 0.12
                    )
                    above = pregrasp.copy()
                    above[2] += 0.0 if abs(approach[2]) > 0.6 else 0.06
                    targets = [
                        (clearance, ori, start),
                        (above, initial_rotation, start),
                        (pregrasp, initial_rotation, start),
                    ]
                    for fraction in np.linspace(0, 1, 11):
                        delta = fraction * (end - start)
                        if slide:
                            point, rotation = initial_handle + axis * delta, initial_rotation
                        else:
                            turn = Rotation.from_rotvec(axis * delta).as_matrix()
                            point = anchor + turn @ (initial_handle - anchor)
                            rotation = (
                                Rotation.from_rotvec(axis * delta * follow).as_matrix()
                                @ initial_rotation
                            )
                        targets.append((point, rotation, start + delta))
                    point, rotation, _ = targets[-1]
                    targets.append((point - rotation @ local[:, 2] * 0.15, rotation, end))
                    samples = []
                    partial_cost = 0.0
                    for point, rotation, value in targets:
                        previous = qpos.copy()
                        qpos[joint.qposadr[0]] = value
                        if slide:
                            for name in fixture.get("contents", ()):
                                q = int(model.joint(name + "_free").qposadr[0])
                                qpos[q : q + 3] = data.qpos[q : q + 3] + axis * (value - start)
                        position = point - rotation @ offset
                        # Follow variants share their approach. Reuse only exact
                        # IK inputs within this immutable model/planning request.
                        key = (qpos.tobytes(), position.tobytes(), rotation.tobytes())
                        result = solved_poses.get(key)
                        if result is None:
                            result = solve_pose(
                                model,
                                qpos,
                                qids,
                                dofs,
                                limits,
                                site,
                                position,
                                rotation,
                                scratch=solver,
                                iterations=300,
                            )
                            solved_poses[key] = result
                        if (
                            result["position_error_m"] > 0.004
                            or result["orientation_error_rad"] > 0.04
                            or result["collision_cost"] > 0.2
                        ):
                            if diagnostics is not None:
                                diagnostics.append(
                                    dict(
                                        phase=len(samples),
                                        reason="pose",
                                        angle=angle,
                                        slope=slope,
                                        sign=sign,
                                        follow=follow,
                                        **result,
                                    )
                                )
                            break
                        partial_cost += result["cost"]
                        # Every pose cost is nonnegative; this path cannot beat the best.
                        if best is not None and partial_cost >= best["cost"]:
                            break
                        qpos[qids] = result["joints_rad"]
                        clear = True
                        for alpha in np.linspace(0, 1, 9)[1:]:
                            solver.qpos[:] = previous * (1 - alpha) + qpos * alpha
                            mujoco.mj_kinematics(model, solver)
                            mujoco.mj_collision(model, solver)
                            if blocked():
                                clear = False
                                if diagnostics is not None:
                                    collisions = []
                                    for c in solver.contact[: solver.ncon]:
                                        names = [
                                            model.geom(g).name or "" for g in (c.geom1, c.geom2)
                                        ]
                                        if c.dist < -0.004 and any(
                                            n.startswith(("robot0_", "gripper0_")) for n in names
                                        ):
                                            collisions.append(
                                                dict(geoms=names, penetration_m=-float(c.dist))
                                            )
                                    diagnostics.append(
                                        dict(
                                            phase=len(samples), reason="path", collisions=collisions
                                        )
                                    )
                                break
                        if not clear:
                            break
                        samples.append(result)
                    if len(samples) == len(targets):
                        cost = sum(s["cost"] for s in samples)
                        if best is None or cost < best["cost"]:
                            best = dict(
                                cost=cost,
                                rotation=initial_rotation.tolist(),
                                approach=approach.tolist(),
                                follow=follow,
                                start=start,
                                end=end,
                                waypoints=samples,
                            )
        if best is not None:
            return best
    return best


class HouseholdFixtureController:
    def __init__(self, native):
        self.env = native
        self.robot = native.robots[0]
        self.arm = self.robot.part_controllers["right"]
        self.controls = self.robot.composite_controller
        self.plan = native.fixture_plan
        if self.plan is None:
            raise ValueError("Storage operation requires a checked joint path")
        self.points = np.asarray([s["joints_rad"] for s in self.plan["waypoints"]])
        self.stage, self.age = "settle", 0
        self.hold = self.robot._joint_positions.copy()
        self.fraction = 0.0
        self.integral = np.zeros(7)
        self.events = []
        model = native.sim.model._model
        self.joint_limits = model.jnt_range[
            [model.joint(name).id for name in self.robot.robot_model.joints]
        ]

    def begin(self, stage):
        self.stage, self.age = stage, 0
        self.integral *= 0.25

    def drive(self, target, grip):
        actual = self.robot._joint_positions
        error = target - actual
        if np.max(abs(error)) < 0.15:
            self.integral = np.clip(self.integral + error / 20, -0.06, 0.06)
        else:
            self.integral *= 0.5
        # Compensate static joint friction through recorded native commands.
        # An achieved-position P loop alone can stop short of a thin handle.
        command = np.clip(
            target + 1.5 * self.integral,
            self.joint_limits[:, 0] + 0.005,
            self.joint_limits[:, 1] - 0.005,
        )
        delta = (command - actual) / self.arm.output_max
        # Preserve the checked direction in joint space. Independent clipping
        # let short moves finish while a long wrist rotation was still underway.
        delta /= max(1.0, float(np.max(abs(delta))))
        return self.controls.create_action_vector({"right": delta, "right_gripper": [grip]})

    def plan_retreat(self):
        rotation = self.arm.ref_ori_mat.copy()
        point = self.arm.ref_pos - rotation[:, 2] * 0.15
        candidates = []
        import mujoco

        model, actual = self.env.sim.model._model, self.env.sim.data._data
        scratch = mujoco.MjData(model)
        qids = self.robot._ref_joint_pos_indexes

        def clear_path(joints):
            for alpha in np.linspace(0, 1, 17)[1:]:
                scratch.qpos[:] = actual.qpos
                scratch.qpos[qids] = (1 - alpha) * self.robot._joint_positions + alpha * joints
                mujoco.mj_kinematics(model, scratch)
                mujoco.mj_collision(model, scratch)
                for contact in scratch.contact[: scratch.ncon]:
                    if contact.dist >= -0.004:
                        continue
                    names = [model.geom(g).name or "" for g in (contact.geom1, contact.geom2)]
                    robot = [n.startswith(("robot0_", "gripper0_")) for n in names]
                    if sum(robot) == 1 and names[1 if robot[0] else 0] not in (
                        "floor",
                        "robot_station_pedestal",
                    ):
                        return False
            return True

        for retreat_point in (
            self.arm.ref_pos + [0, 0, 0.15],
            *(point + [0, 0, lift] for lift in (0.0, 0.05, 0.10, 0.20, 0.30)),
        ):
            sample = pose_cost(self.env, retreat_point, rotation, return_details=True)
            if (
                sample["position_error_m"] < 0.004
                and sample["orientation_error_rad"] < 0.04
                and sample["collision_cost"] < 0.2
                and clear_path(np.asarray(sample["joints_rad"]))
            ):
                candidates.append((sample["cost"], sample))
                break
        if candidates:
            sample = min(candidates, key=lambda row: row[0])[1]
            self.retreat = np.asarray(sample["joints_rad"])
            self.events.append(
                dict(kind="retreat", fixture_position=self.env.fixture_position(), solution=sample)
            )
        else:
            self.retreat = np.clip(
                self.robot._joint_positions + self.points[-1] - self.points[-2],
                self.joint_limits[:, 0] + 0.005,
                self.joint_limits[:, 1] - 0.005,
            )

    def action(self):
        self.age += 1
        if self.stage == "settle":
            if self.age >= 15:
                self.begin("raise")
            return self.drive(self.hold, -1.0)
        stages = ("raise", "above", "approach", "insert")
        if self.stage in stages:
            index = stages.index(self.stage)
            target = self.points[index]
            if (
                np.max(abs(target - self.robot._joint_positions)) < (0.012 if index == 3 else 0.025)
                or self.age >= 160
            ):
                self.begin(stages[index + 1] if index < 3 else "close")
            return self.drive(target, -1.0)
        if self.stage == "close":
            if self.age >= 30:
                self.begin("operate")
            return self.drive(self.points[3], 1.0)
        if self.stage == "operate":
            rate = 0.10 if self.env.fixture_is_slide else 0.35
            span = self.plan["end"] - self.plan["start"]
            measured = (self.env.fixture_position() - self.plan["start"]) / span
            self.fraction = float(
                np.clip(
                    min(
                        self.fraction + rate / (20 * abs(span)),
                        measured + (0.04 if self.env.goal_kind == "close" else 0.08),
                    ),
                    0,
                    1,
                )
            )
            index = min(9, int(self.fraction * 10))
            alpha = self.fraction * 10 - index
            target = self.points[3 + index] * (1 - alpha) + self.points[4 + index] * alpha
            error = abs(self.env.fixture_position() - self.env.fixture_goal)
            tolerance = 0.005 if self.env.goal_kind == "close" else 0.03
            if error < tolerance * self.env.fixture_range or self.age >= 650:
                self.hold = self.robot._joint_positions.copy()
                self.begin("release")
            return self.drive(target, 1.0)
        if self.stage == "release":
            if self.age >= 25:
                self.plan_retreat()
                self.begin("retreat")
            return self.drive(self.hold, -1.0)
        return self.drive(self.retreat, -1.0)
