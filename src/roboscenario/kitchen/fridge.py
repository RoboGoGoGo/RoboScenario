"""Mobile Panda retrieval from the Home kitchen refrigerator."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from ..asset_arm import mount_tree
from .drive import Drive

MILK = "milk_carton"
TABLE = "dining_table"
COLD = "refrigerator"
X = -1.68
Y = 0.94
# Facing the table after the pivot, the robot's left is world +X.
ENDS = {"left": -1.33, "right": -1.87}
# Grasp the carton near the top of the straight walls so the palm clears the seal.
GRIP_HEIGHT = 0.186
GOALS = {"fetch_milk_" + side: (MILK, side) for side in ENDS}
TASKS = {
    key: f"Open the refrigerator, take out the milk and set it on the dining table to the {side} of the napkin dispenser."
    for key, (_, side) in GOALS.items()
}


def target(side):
    return [ENDS[side], 0.05, 0.766]


def aim(x, y, z, t=0, a=np.pi / 2, flip=1):
    return np.array(
        [
            [x, -y, z],
            [flip * np.cos(t), -flip * np.sin(t), 0],
            [-np.sin(t) * np.cos(a), -np.cos(t) * np.cos(a), -np.sin(a)],
        ]
    )


def solve(s, t, q):
    """Fit tip midpoint, jaw axis and approach direction with bounded inverse kinematics."""
    rig = s.arm.rig
    lim = s.model.limits[2:10].T.copy()
    lim[0] += 0.00005
    lim[1] -= 0.00005

    def err(q):
        p = rig.interaction_points(dict(zip(s.model.joint_names[2:10], q)))
        a, b, w = [p[k] for k in ["left_contact", "right_contact", "wrist"]]
        f = np.array([(a + b) / 2, (b - a) / 0.076, ((a + b) / 2 - w) / 0.0934])
        return ((t - f) * np.array([1, 0.20, 0.20])[:, None]).ravel()

    q = q.copy()
    for _ in range(30):
        diff = err(q)
        if np.linalg.norm(diff) < 1e-7:
            return q
        J = np.array([(diff - err(q + d)) / 1e-6 for d in np.eye(8) * 1e-6]).T
        for _ in range(6):
            dq = np.linalg.solve(J.T @ J + np.eye(8) * 0.00001, J.T @ diff)
            blocked = ((q <= lim[0] + 0.00001) & (dq < 0)) | ((q >= lim[1] - 0.00001) & (dq > 0))
            if not blocked.any():
                break
            J[:, blocked] = 0
        q = np.clip(q + dq / max(1, np.linalg.norm(dq) / 0.36), *lim)
    raise ValueError(("Unreachable refrigerator waypoint", q.round(3), t))


def setup(s, layout, park, rig, dt, legacy_fridge):
    rng = np.random.default_rng(s.seed)
    # Move the freestanding drawers down the same wall to clear the elbow sweep.
    pantry = layout["pantry_drawers"]
    layout[pantry.name] = replace(pantry, center=tuple(np.array(pantry.center) - [0, 0.42, 0]))
    cold = layout[COLD]
    if not legacy_fridge:
        cold = replace(cold, asset=ra.simulation_asset("refrigerator_column"))
    (joint,) = cold.asset.joints
    # Configure a stay-open friction hinge, retaining the return spring.
    joint = replace(joint, resistance=0.92)
    cold = layout[COLD] = replace(
        cold,
        asset=replace(
            cold.asset,
            joints=(joint,),
            parts=tuple(b for b in cold.asset.parts if not b.name.startswith("shelf_2")),
            sites=tuple(site for site in cold.asset.sites if site.part != "shelf_2"),
        ),
    )
    pickup = -2.046 + rng.uniform(-0.009, 0.009)
    milk = layout[MILK] = ra.Place(MILK, ra.reference("milk_carton"), (pickup, 1.663, 0.837), 0.0)
    base = layout[park.name] = replace(park, center=(X, Y, 0.0))
    s.arm = mount_tree(base, rig, parked=True)
    s.model = s.arm.physics
    s.jaws = [10, 11]
    s.items = (MILK,)
    s.pull = next(part for part in cold.asset.parts if part.name == "door_pull")
    s.cold = cold
    s.support = COLD
    s.places = tuple(layout.values())
    s.destination_bounds = layout[TABLE].bounds
    s.moves = []

    def pose(q, y=Y, yaw=0.0, gap=0.022):
        return np.r_[ra.robots.wheel_angles(base.asset, y - Y, yaw), q, gap - 0.038, 0.038 - gap]

    def move(q, n, g=0):
        s.moves.append((q, n, g))

    def hand(t):
        point = (cold.root @ joint.transform(t) @ np.r_[joint.handle, 1])[:3]
        return aim(
            X - point[0], point[1] - (Y - 0.195 * t), point[2], t - np.pi / 2 + 0.43, 0.32, -1
        )

    def away(f, d):
        f = f.copy()
        f[0] -= d * f[2]
        return f

    q = solve(s, hand(0), np.array([0.13, -0.63, 1.1, 0.55, 0.04, 1.0, 0.57, 0.73]))
    s.start = pose(solve(s, away(hand(0), 0.095), q))
    move(pose(q), 250)
    move(pose(q, gap=0.01), 100, 2)
    for t in np.arange(1, 21) / 20:
        q = solve(s, hand(t), q)
        y = Y - 0.195 * t
        move(pose(q, y, gap=0.01), 100 if t < 0.85 else 175, 2)
    move(pose(q, y), 100)
    withdraw = solve(s, away(hand(t), 0.08), q)
    move(pose(withdraw, y), 200)
    g = s.arm.coordinates("grasp")[2:10]
    carry = s.arm.coordinates("carry")[2:10]

    def openpose(q, y):
        return pose(q, y, gap=0.039)

    move(openpose(withdraw, 0.615), 250)
    # Fold the wrist clear of the open door before driving up to the shelf.
    move(openpose(np.array([0.151, 0.270, -0.183, 1.339, -0.703, 1.254, 1.141, 0.201]), 0.615), 525)
    move(openpose(carry, 0.615), 525)
    move(openpose(carry, y), 250)
    reach = 0.53
    load = 1.665 - reach
    grab = solve(s, aim(X - pickup, reach, 0.837 + GRIP_HEIGHT), g)
    high = grab.copy()
    high[0] += 0.078
    move(openpose(high, y), 275)
    move(openpose(high, load), 500)
    move(openpose(grab, load), 275)
    move(pose(grab, load, gap=0.036), 100, 4.5)
    move(pose(high, load, gap=0.036), 275, 4.5)
    pivot = 0.81
    move(pose(high, pivot, gap=0.036), 525, 4.5)
    move(pose(carry, pivot, gap=0.036), 300, 4.5)
    # After turning, the chassis origin is 2 axle offsets farther south.
    end = 2 * pivot - (0.05 + reach + 2 * s.arm.rig.interaction_points()["left_axle"][1])
    release = solve(s, aim(ENDS[s.landmark] - X, reach, 0.766 + GRIP_HEIGHT + 0.003), g)
    above = release.copy()
    # Keep the carton above the napkin dispenser until the wrist clears it.
    above[0] += 0.102
    move(pose(carry, pivot, -np.pi, 0.036), 1050, 4.5)
    move(pose(above, end, -np.pi, 0.036), 400, 4.5)
    move(pose(release, end, -np.pi, 0.036), 300, 4.5)
    move(pose(release, end, -np.pi, 0.039), 100)
    move(pose(above, end, -np.pi, 0.039), 300)
    s.steps = sum(n for _, n, _ in s.moves)
    s.drive = Drive(s, [cold, layout[TABLE], milk], dt)
    s.drive.destination = TABLE
    s.world = s.drive.world
    s.contact_parts = tuple(name for name, _ in s.arm._pads())
    s.initial = s.world.state_dict()


def score(s, data):
    """Require a closed start, a handle pull, a free carton and a stable table release."""
    from .drive import odometry
    from .outcomes import WINDOW, _clear, _first

    _, yaw, wheels, travel, residual, invalid = odometry(s, data)
    angle = data["door_q"]
    grip = data["jaw_n"][:, 0]
    held = (grip > 0.2).all(axis=1) & (data["support_n"][:, 0] < 0.1)
    pos = data["position"][:, 0]
    rise = pos[:, 2] - pos[0, 2]
    events = {}

    def outcome(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            travel_m=float(abs(np.diff(travel)).sum()),
            turn_deg=float(np.rad2deg(yaw[-1])),
            wheel_rad=wheels[-1].tolist(),
            odometry_error_m=float(residual.max()),
            destination=TABLE,
            door_deg=float(np.rad2deg(angle.max())),
            peak_rise_m=float(rise.max()),
            final_delta_m=(pos[-1] - pos[0]).tolist(),
        )

    if invalid:
        return outcome("inconsistent_wheel_motion")
    if (data["contact_n"] > 0.1).any():
        return outcome("jaw_hit_fixture")
    pull = (data["handle_n"] > 0.2).all(axis=1)
    touch = _first(pull)
    if angle[0] > 0.001 or touch is None or angle[:touch].max() > 0.08:
        return outcome("no_handle_grasp")
    events["handle"] = touch
    opened = _first(angle > 0.9, touch)
    if opened is None or (pull & (angle > 0.6) & (angle < 0.9)).sum() < WINDOW:
        return outcome("no_opening")
    events["opened"] = opened
    lift = _first(held & (rise > 0.055), opened)
    if (
        lift is None
        or (grip[:opened] > 0.1).any()
        or np.linalg.norm(pos[:opened] - pos[0], axis=1).max() > 0.005
        or not (data["support_n"][1:opened, 0] > 0.1).any()
    ):
        return outcome("no_shelf_lift")
    events["lift"] = lift
    clear = _first((pos[:, 1] < 1.47) & (rise > 0.05), lift)
    if clear is None or angle[opened:clear].min() < 0.87 or (data["handle_n"][lift:] > 0.2).any():
        return outcome("blocked_exit")
    events["extracted"] = clear
    stopped = (abs(data["v"][:, :2]) < 0.04).all(axis=1)
    turned = _first(abs(abs(yaw) - np.pi) < 0.025, clear)
    if turned is None or abs(yaw[:clear]).max() > 0.04:
        return outcome("no_loaded_turn")
    events["turned"] = turned
    dist = np.linalg.norm(pos[:, :2] - target(s.landmark)[:2], axis=1)
    arrival = _first((dist < 0.03) & stopped & held, turned)
    if arrival is None or not held[lift : arrival + 1].all():
        return outcome("missed_delivery")
    events["arrived"] = arrival
    upright = (data["rotation"][:, 0] @ data["rotation"][0, 0].T)[:, 2, 2] > 0.985
    settled = (
        (data["table_support_n"][:, 0] > 0.1)
        & (grip == 0).all(axis=1)
        & (dist < 0.02)
        & (abs(rise + 0.071) < 0.002)
        & upright
        & stopped
    )
    if not settled[-WINDOW:].all() or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001:
        return outcome("not_settled_on_table")
    events["settled"] = _first(settled, arrival)
    if not _clear(s, data):
        return outcome("scenery_overlap")
    return outcome()
