"""Scratch collision planning for the authored planar mobile base.

Routes use privileged native geometry. Execution still requires actual native
actuator inputs and contact checks; a plan alone establishes no navigation
success. Wheel dynamics and tipping are outside this base model.
"""

import copy
import heapq
import itertools
import math

import numpy as np


def wrap_angle(value):
    return math.atan2(math.sin(value), math.cos(value))


class RoutePlanningError(ValueError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


def base_layout(native):
    """Resolve the native planar axes and actuator scales, without Panda assumptions."""
    import mujoco

    robot = native.robots[0]
    model, data = native.sim.model._model, native.sim.data._data
    ids = np.array([model.joint(n).id for n in robot.robot_model.base_joints])
    expected = [
        mujoco.mjtJoint.mjJNT_SLIDE,
        mujoco.mjtJoint.mjJNT_SLIDE,
        mujoco.mjtJoint.mjJNT_HINGE,
    ]
    if len(ids) != 3 or list(model.jnt_type[ids]) != expected:
        raise ValueError("Use the declared planar slide/slide/yaw base")
    if not np.allclose(model.jnt_axis[ids], np.eye(3), atol=1e-10):
        raise ValueError("Use the declared orthogonal forward-X/side-Y/yaw-Z axes")
    body = int(model.jnt_bodyid[ids[0]])
    if np.any(model.jnt_bodyid[ids] != body):
        raise ValueError("The planar base joints must share their native body")
    parent = int(model.body_parentid[body])
    basis = data.xmat[parent].reshape(3, 3)[:2, :2].copy()
    site = model.site(robot.robot_model.base.correct_naming("center")).id
    return ids, model.jnt_qposadr[ids], model.jnt_dofadr[ids], basis, site


class PoseChecker:
    """Check a frozen arm and, when held, its payload on independent native data."""

    def __init__(self, native, *, attached=True, clearance=0.01):
        import mujoco

        if not 0 <= clearance <= 0.05:
            raise ValueError("Choose a collision clearance between zero and five centimetres")
        self.model = copy.copy(native.sim.model._model)
        self.data = mujoco.MjData(self.model)
        self.original = native.sim.data._data.qpos.copy()
        self.state = native.household
        self.ids, self.qids, self.dofs, self.basis, self.base_site = base_layout(native)
        actual = native.sim.data._data
        self.parent_heading = math.atan2(self.basis[1, 0], self.basis[0, 0])
        self.clearance = clearance
        self.attached = attached
        self.robot_geoms = {
            g
            for g in range(self.model.ngeom)
            if (self.model.geom(g).name or "").startswith(("robot0_", "gripper0_", "mobilebase0_"))
            and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
        }
        self.target_geoms = self.state.geoms if attached else set()
        self.relevant = self.robot_geoms | self.target_geoms
        for geom in self.relevant:
            self.model.geom_margin[geom] += clearance
        self.site = native.robots[0].eef_site_id["right"]
        rotation = actual.site_xmat[self.site].reshape(3, 3)
        self.payload_offset = rotation.T @ (
            actual.xipos[self.state.target] - actual.site_xpos[self.site]
        )
        self.payload_rotation = rotation.T @ actual.xmat[self.state.target].reshape(3, 3)
        self.payload_q = int(self.model.jnt_qposadr[self.model.body_jntadr[self.state.target]])
        if attached:
            evidence = self.state.evidence()
            if not all(evidence["gripper_contacts"]) or evidence["external_support"]:
                raise ValueError(
                    "A carried-payload route requires an actual unsupported native grasp"
                )
        self.templates, self.cache = {}, {}
        self.checked = self.blocked = 0
        self.last_blocked = None

    def template(self, heading):
        """Calibrate slide-to-world translation at the chosen native yaw angle."""
        import mujoco

        key = round(wrap_angle(heading), 9)
        if key not in self.templates:
            data, model = self.data, self.model
            data.qpos[:] = self.original
            data.qpos[self.qids[:2]] = 0.0
            data.qpos[self.qids[2]] = model.qpos0[self.qids[2]] + wrap_angle(
                heading - self.parent_heading
            )
            mujoco.mj_kinematics(model, data)
            origin = data.site_xpos[self.base_site, :2].copy()
            columns = []
            for q in self.qids[:2]:
                data.qpos[q] = 1.0
                mujoco.mj_kinematics(model, data)
                columns.append(data.site_xpos[self.base_site, :2] - origin)
                data.qpos[q] = 0.0
            self.templates[key] = (
                origin,
                np.linalg.inv(np.column_stack(columns)),
                float(data.qpos[self.qids[2]]),
            )
        return self.templates[key]

    def valid(self, pose):
        import mujoco

        x, y, heading = map(float, pose)
        key = (round(x, 6), round(y, 6), round(wrap_angle(heading), 6))
        if key in self.cache:
            return self.cache[key]
        self.checked += 1
        data, model = self.data, self.model
        origin, inverse, yaw = self.template(heading)
        data.qpos[:] = self.original
        data.qpos[self.qids[:2]] = inverse @ (np.array([x, y]) - origin)
        data.qpos[self.qids[2]] = yaw
        mujoco.mj_kinematics(model, data)
        if self.attached:
            rotation = data.site_xmat[self.site].reshape(3, 3)
            body_rotation = rotation @ self.payload_rotation
            centre = data.site_xpos[self.site] + rotation @ self.payload_offset
            q = self.payload_q
            data.qpos[q : q + 3] = centre - body_rotation @ model.body_ipos[self.state.target]
            mujoco.mju_mat2Quat(data.qpos[q + 3 : q + 7], body_rotation.ravel())
            mujoco.mj_kinematics(model, data)
        mujoco.mj_collision(model, data)
        chassis, floor = self.state.chassis, self.state.floor
        half = abs(data.geom_xmat[chassis].reshape(3, 3)) @ model.geom_size[chassis]
        centre = data.geom_xpos[chassis] - data.geom_xpos[floor]
        on_floor = np.all(centre[:2] - half[:2] > -model.geom_size[floor, :2] + 0.005) and np.all(
            centre[:2] + half[:2] < model.geom_size[floor, :2] - 0.005
        )
        reason = None if on_floor else {"kind": "finite-floor"}
        if reason is None:
            for contact in data.contact[: data.ncon]:
                a, b = int(contact.geom1), int(contact.geom2)
                if not ({a, b} & self.relevant):
                    continue
                both_robot = a in self.robot_geoms and b in self.robot_geoms
                both_payload = a in self.target_geoms and b in self.target_geoms
                if both_payload or (both_robot and contact.dist >= -0.004):
                    continue
                other = b if a in self.relevant else a
                this = a if a in self.relevant else b
                names = [model.geom(g).name or "" for g in (a, b)]
                if (a in self.target_geoms or b in self.target_geoms) and any(
                    n.startswith("gripper0_") for n in names
                ):
                    continue
                if other == floor and (model.geom(this).name or "").startswith("mobilebase0_"):
                    continue
                if contact.dist < (-0.004 if both_robot else self.clearance):
                    reason = {
                        "kind": "collision",
                        "geoms": names,
                        "distance_m": float(contact.dist),
                    }
                    break
        allowed = reason is None
        self.cache[key] = allowed
        if not allowed:
            self.blocked += 1
            self.last_blocked = {"pose": [x, y, heading], **reason}
        return allowed

    def edge(self, start, end):
        start, end = np.asarray(start), np.asarray(end)
        delta = end - start
        delta[2] = wrap_angle(delta[2])
        samples = max(
            1,
            math.ceil(np.linalg.norm(delta[:2]) / 0.025),
            math.ceil(abs(delta[2]) / math.radians(5)),
        )
        return all(self.valid(start + delta * t) for t in np.linspace(0, 1, samples + 1))


def plan_base_route(
    native,
    goal,
    *,
    resolution=0.08,
    yaw_bins=16,
    clearance=0.01,
    max_expansions=6000,
    attached=True,
    cancelled=lambda: False,
):
    """A* over native holonomic base poses, with checked translation/rotation edges."""
    if resolution <= 0 or yaw_bins < 8 or max_expansions < 1:
        raise ValueError(
            "Choose a positive grid resolution, at least eight headings and a search budget"
        )
    checker = PoseChecker(native, attached=attached, clearance=clearance)
    data = native.sim.data._data
    xy = data.site_xpos[checker.base_site, :2].copy()
    rotation = data.site_xmat[checker.base_site].reshape(3, 3)
    heading = math.atan2(rotation[1, 0], rotation[0, 0])
    angle_step = 2 * math.pi / yaw_bins
    start = (0, 0, int(round(heading / angle_step)) % yaw_bins)
    goal = np.asarray(goal, dtype=float)
    if goal.shape != (3,) or not np.isfinite(goal).all():
        raise ValueError("A route goal is a finite world X, Y and heading")
    diagnostics = {
        "resolution_m": resolution,
        "yaw_bins": yaw_bins,
        "clearance_m": clearance,
        "expanded": 0,
    }

    def pose(node):
        return np.r_[xy + resolution * np.asarray(node[:2]), node[2] * angle_step]

    def heuristic(node):
        point = pose(node)
        return float(
            np.linalg.norm(point[:2] - goal[:2]) + 0.25 * abs(wrap_angle(point[2] - goal[2]))
        )

    def failure(message):
        diagnostics.update(
            checked_poses=checker.checked,
            blocked_poses=checker.blocked,
            last_blocked=checker.last_blocked,
        )
        raise RoutePlanningError(message, diagnostics)

    if not checker.edge(np.r_[xy, heading], pose(start)) or not checker.valid(goal):
        failure("The current grasp or requested destination has no clearance")
    queue = []
    serial = itertools.count()
    heapq.heappush(queue, (heuristic(start), next(serial), 0.0, start))
    costs = {start: 0.0}
    parents = {}
    finish = None
    while queue and diagnostics["expanded"] < max_expansions:
        if cancelled():
            failure("Route planning cancelled")
        _, _, cost, node = heapq.heappop(queue)
        if cost > costs[node] + 1e-10:
            continue
        diagnostics["expanded"] += 1
        point = pose(node)
        if (
            np.linalg.norm(point[:2] - goal[:2]) <= resolution * 1.5
            and abs(wrap_angle(point[2] - goal[2])) <= angle_step / 2
            and checker.edge(point, goal)
        ):
            finish = node
            break
        neighbours = [
            ((node[0] + dx, node[1] + dy, node[2]), resolution * math.hypot(dx, dy))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1))
        ]
        neighbours += [
            ((node[0], node[1], (node[2] + turn) % yaw_bins), 0.25 * angle_step) for turn in (-1, 1)
        ]
        for other, distance in neighbours:
            candidate = cost + distance
            if candidate >= costs.get(other, math.inf) or not checker.edge(point, pose(other)):
                continue
            costs[other] = candidate
            parents[other] = node
            heapq.heappush(queue, (candidate + heuristic(other), next(serial), candidate, other))
    if finish is None:
        failure("No collision-checked route within the search budget")
    nodes = [finish]
    while nodes[-1] in parents:
        nodes.append(parents[nodes[-1]])
    raw = [np.r_[xy, heading]] + [pose(n) for n in reversed(nodes)] + [goal]
    route = [raw[0]]
    index = 1
    while index < len(raw):
        end = index
        # Keep in-place rotation waypoints so execution follows the selected
        # direction around obstacles instead of taking an ambiguous half-turn.
        while (
            end + 1 < len(raw)
            and abs(wrap_angle(raw[end + 1][2] - route[-1][2])) < 1e-8
            and checker.edge(route[-1], raw[end + 1])
        ):
            end += 1
        route.append(raw[end])
        index = end + 1
    diagnostics.update(
        checked_poses=checker.checked,
        blocked_poses=checker.blocked,
        route=[p.tolist() for p in route],
        cost_m=costs[finish],
    )
    return diagnostics


def base_action(native, goal, *, max_speed=0.18, max_yaw_speed=0.25):
    """Use native velocity actuators, compensating their measured Coulomb friction."""
    model, data = native.sim.model._model, native.sim.data._data
    robot = native.robots[0]
    ids, _, dofs, basis, site = base_layout(native)
    actuators = robot._ref_actuators_indexes_dict[robot.base]
    if not np.allclose(model.actuator_gear[actuators, 0], 1):
        raise ValueError("Use the declared unit-gear planar velocity actuators")
    rotation = data.site_xmat[site].reshape(3, 3)[:2, :2]
    angle = math.atan2(rotation[1, 0], rotation[0, 0])
    error = np.asarray(goal[:2]) - data.site_xpos[site, :2]
    velocity = 3 * error
    velocity *= min(1.0, max_speed / max(1e-12, np.linalg.norm(velocity)))
    if np.linalg.norm(error) < 0.003:
        velocity[:] = 0.0
    yaw_error = wrap_angle(float(goal[2]) - angle)
    omega = (
        float(np.clip(2.5 * yaw_error, -max_yaw_speed, max_yaw_speed))
        if abs(yaw_error) > 0.006
        else 0.0
    )
    anchor = model.jnt_pos[ids[2], :2]
    velocity += rotation @ np.array([-anchor[1], anchor[0]]) * omega
    desired = np.r_[np.linalg.solve(basis, velocity), omega]
    # The velocity actuators act along the original slide axes. Compensate
    # friction there, then express their normalized request in the current
    # body frame expected by the axis-aware native base controller.
    friction = model.dof_frictionloss[dofs] / model.actuator_gainprm[actuators, 0]
    desired += friction * np.sign(desired)
    limits = model.actuator_ctrlrange[actuators]
    normalized = (desired - limits.mean(1)) / ((limits[:, 1] - limits[:, 0]) / 2)
    relative = np.linalg.solve(basis, rotation)
    normalized[:2] = np.linalg.solve(relative, normalized[:2])
    return np.clip(normalized, -1.0, 1.0)
