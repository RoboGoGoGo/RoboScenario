"""Differential-drive transport between the Home coffee counter and island."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from .counter import INGREDIENTS

ISLAND = "cabinet_5"
LANDINGS = {"bowl": -0.105, "cup": 0.28}
GOALS = {
    f"deliver_{key}_{side}": (asset, side)
    for key, asset in INGREDIENTS.items()
    for side in LANDINGS
}
TASKS = {
    f"deliver_{key}_{side}": f"Pick up the {key} on the coffee counter, drive to the island and set it down near the {side}."
    for key in INGREDIENTS
    for side in LANDINGS
}


def target(side):
    return [1.11 + LANDINGS[side], -0.485, 0.90]


def goals(keys):
    return tuple(f"deliver_{key}_{side}" for key in keys for side in LANDINGS)


class Drive:
    """Add passive planar coordinates at the drive axle to the native robot tree.

    The action still consists of two wheel torques and ten manipulator efforts.
    The rolling reaction is computed before the contact solve at each tick.
    """

    def __init__(self, station, places, dt, *, pad_midpoints=False, iterations=12):
        self.dt = dt
        self.destination = ISLAND
        model = station.model
        self.base = station.arm.base
        if model.joint_names[:2] != ("left_wheel", "right_wheel"):
            raise ValueError("Expected Mobile Panda drive joints first")
        self.axle = (
            station.arm.rig.interaction_points()["left_axle"]
            + station.arm.rig.interaction_points()["right_axle"]
        ) / 2
        self.axle[2] = 0.0
        self.origin = self.base.center + self.base.root[:3, :3] @ self.axle
        self.radius = 1 / ra.robots.wheel_angles(self.base.asset, 1.0)[0]
        self.turn = 0.5 / ra.robots.wheel_angles(self.base.asset, 0.0, 1.0)[1]
        a = model.arm
        offset = np.vstack([np.zeros(3), self.origin, np.zeros((2, 3)), -self.axle, a.offset[2:]])
        rot = np.concatenate([np.tile(np.eye(3), (4, 1, 1)), a.rotation[1:]])
        rot[3] = self.base.root[:3, :3]
        rot[4] = np.eye(3)
        self.arm = a._replace(
            parent=np.r_[0, 0, 1, 2, 3, a.parent[2:] + 3],
            joint=np.r_[-1, 0, 1, 2, -1, a.joint[2:] + 3],
            offset=offset,
            rotation=rot,
            axis=np.vstack([np.eye(3), a.axis]),
            slide=np.r_[True, True, False, a.slide],
            mass=np.r_[np.zeros(3), a.mass],
            com=np.vstack([np.zeros((3, 3)), a.com]),
            inertia=np.concatenate([np.zeros((3, 3, 3)), a.inertia]),
            armature=np.r_[np.zeros(3), a.armature],
            damping=np.r_[np.zeros(3), a.damping],
        )
        spheres = [replace(p, body=p.body + 3) for p in station.arm.finger_contacts()]
        if pad_midpoints:
            # The narrow drawer pull can fit between the corner probes.
            # Sample the middle of each pad edge as well, retaining the corners.
            dense = []
            for a, b in zip(spheres[::2], spheres[1::2], strict=True):
                midpoint = tuple((np.array(a.center) + b.center) / 2)
                dense.extend((a, replace(a, center=midpoint), b))
            spheres = dense
        self.probes_per_jaw = len(spheres) // 2
        opts = model.world_options()
        opts.update(
            arm=self.arm,
            spheres=tuple(spheres),
            limits=np.vstack([np.tile([-10.0, 10.0], (3, 1)), model.limits]),
            speed_limits=np.r_[3.0, 3.0, 6.0, model.speed],
            frictionloss=np.r_[np.zeros(5), model.frictionloss[2:]],
        )
        # The internal effort includes ground reactions. Motor limits apply before projection.
        opts.pop("effort_limits")
        self.world = ra.make_world(
            places, dt=dt, q=np.r_[np.zeros(3), station.start], iterations=iterations, **opts
        )

    def rolling(self, q):
        # S maps wheel and arm rates to the full tree velocity.
        yaw = self.base.yaw + q[2]
        S = np.eye(len(q), len(q) - 3, k=-3)
        S[0, :2] = np.sin(yaw) * self.radius / 2
        S[1, :2] = -np.cos(yaw) * self.radius / 2
        S[2, :2] = [-self.turn, self.turn]
        return S

    def terms(self, state):
        q, v = state["arm.q"], state["arm.v"]
        M, b, *_ = dynamics(self.arm, q, v)
        S = self.rolling(q)
        correction = (S @ v[3:] - v) / self.dt
        return M, b, S, correction

    def control(self, state, ref, rate):
        M, b, S, correction = self.terms(state)
        q, v = state["arm.q"][3:], state["arm.v"][3:]
        gains = np.full(len(q), 85.0)
        gains[:2] = 24.0
        accel = gains**2 * (ref - q) + 2 * gains * (rate - v)
        return S.T @ (b + M @ (S @ accel + correction))

    def step(self, command):
        M, b, S, correction = self.terms(self.world.observe())
        # Project onto the instantaneous rolling subspace. The reaction
        # does no work in its allowed directions (S.T @ reaction == 0).
        bias = b + M @ correction
        accel = np.linalg.solve(S.T @ M @ S, command - S.T @ bias)
        state = self.world.step({"arm.effort": bias + M @ S @ accel})
        state["arm.effort"] = command.copy()
        return state

    def roots(self, q):
        yaw = q[:, 2] + self.base.yaw
        roots = np.tile(np.eye(4), (len(q), 1, 1))
        roots[:, 0, 0] = roots[:, 1, 1] = np.cos(yaw)
        roots[:, 1, 0] = np.sin(yaw)
        roots[:, 0, 1] = -np.sin(yaw)
        roots[:, :3, 3] = self.origin - roots[:, :3, :3] @ self.axle
        roots[:, :2, 3] += q[:, :2]
        return roots

    def trajectory(self, station, layout, grasp, raised, move):
        wheels = np.zeros(2)

        def segment(pose, n, closed, travel=0.0, yaw=0.0):
            wheels[:] += ra.robots.wheel_angles(self.base.asset, travel, yaw)
            move(pose, n, closed)
            station.moves[-1][0][:2] = wheels

        move(raised, 175, False)
        move(grasp, 200, False)
        move(grasp, 75, True)
        move(raised, 200, True)
        move("carry", 225, True)
        segment("carry", 525, True, -0.45)
        segment("carry", 800, True, yaw=np.pi)
        segment("carry", 525, True, 0.45)
        segment("carry", 75, True)
        release, above = station._poses(layout[station.item], LANDINGS[station.landmark])
        release["torso"] += 0.003
        segment(above, 225, True)
        segment(release, 225, True)
        segment(release, 75, False)
        segment(above, 225, False)
        segment(above, 75, False)


def odometry(station, data):
    drive = station.drive
    roots = data["base_pose"]
    axle = roots[:, :3, 3] + roots[:, :3, :3] @ drive.axle
    heading = np.unwrap(np.arctan2(roots[:, 1, 0], roots[:, 0, 0]))
    yaw = heading - heading[0]
    wheels = data["q"][:, :2] - data["q"][0, :2]
    travel = wheels.mean(axis=1) * drive.radius
    turn = (wheels[:, 1] - wheels[:, 0]) * drive.turn
    delta = np.diff(travel)[:, None] * np.stack(
        [np.sin(heading[:-1]), -np.cos(heading[:-1])], axis=1
    )
    residual = np.linalg.norm(axle[1:, :2] - axle[0, :2] - np.cumsum(delta, axis=0), axis=1)
    invalid = (
        abs(yaw - turn).max() > 0.005
        or residual.max() > 0.003
        or not np.allclose(roots[0], station.arm.base.root)
        or not (abs(data["effort"][:, :2]).max(axis=0) > 0.1).all()
    )
    return axle, yaw, wheels, travel, residual, invalid


def score(station, data):
    """Check wheel odometry, held transport and island contact independently of segment timing."""
    from .outcomes import WINDOW, _clear, _first

    axle, yaw, wheels, travel, residual, invalid = odometry(station, data)
    i = station.items.index(station.item)
    pos = data["position"][:, i]
    rise = pos[:, 2] - pos[0, 2]
    jaws = data["jaw_n"][:, i]
    held = (jaws > 0.2).all(axis=1) & (data["support_n"][:, i] < 0.1)
    events = {}

    def outcome(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            travel_m=float(abs(np.diff(travel)).sum()),
            turn_deg=float(np.rad2deg(yaw[-1])),
            odometry_error_m=float(residual.max()),
            wheel_rad=wheels[-1].tolist(),
            destination=ISLAND,
            peak_rise_m=float(rise.max()),
            final_delta_m=(pos[-1] - pos[0]).tolist(),
        )

    if invalid:
        return outcome("inconsistent_wheel_motion")
    for k, name in enumerate(station.items):
        if k == i:
            continue
        other = data["position"][:, k]
        if (
            np.linalg.norm(other - other[0], axis=1).max() > 0.005
            or (data["jaw_n"][:, k] > 0.1).any()
        ):
            return outcome("disturbed_" + name)
    if (data["contact_n"] > 0.1).any():
        return outcome("jaw_hit_fixture")
    lift = _first(held & (rise > 0.08))
    events["lift"] = lift
    if lift is None or abs(travel[:lift]).max() > 0.01 or abs(yaw[:lift]).max() > 0.02:
        return outcome("no_grasped_lift")
    backed = _first(travel < -0.38, lift)
    if backed is None:
        return outcome("no_departure")
    events["backed_away"] = backed
    turned = _first(abs(abs(yaw) - np.pi) < 0.035, backed)
    if turned is None:
        return outcome("no_turn")
    events["turned"] = turned
    stopped = (np.abs(data["v"][:, :2]) < 0.04).all(axis=1)
    docked = (
        (np.linalg.norm(axle[:, :2] - [1.11, 0.12], axis=1) < 0.025)
        & (abs(abs(yaw) - np.pi) < 0.035)
        & stopped
    )
    arrived = _first(docked, turned)
    if arrived is None or not docked[-WINDOW:].all():
        return outcome("missed_island")
    events["arrived"] = arrived
    if not (held & (rise > 0.08))[lift : arrived + 1].all():
        return outcome("lost_during_drive")
    dist = np.linalg.norm(pos[:, :2] - target(station.landmark)[:2], axis=1)
    above = _first(held & (dist < 0.04) & (rise > 0.06), arrived)
    if above is None or not held[arrived : above + 1].all():
        return outcome("lost_during_transfer")
    rotation = data["rotation"][:, i]
    upright = (rotation @ rotation[0].T)[:, 2, 2] > 0.985
    settled = (
        (data["island_support_n"][:, i] > 0.1)
        & (jaws == 0).all(axis=1)
        & (dist < 0.02)
        & (abs(rise) < 0.002)
        & upright
    )
    if not settled[-WINDOW:].all() or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001:
        return outcome("not_settled_on_island")
    events["settled"] = _first(settled, above)
    if not _clear(station, data):
        return outcome("scenery_overlap")
    return outcome()
