"""Mobile Panda retrieval from the Home kitchen refrigerator."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from ..asset_arm import mount_tree
from . import counter, fruit_bowl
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
GROCERIES = {"milk": MILK, "tomato": "salad_tomato", "jar": "baby_food_jar"}
SHELVES = {
    "groceries": GROCERIES,
    "fruit": {"plum": "plum", "lime": "lime"},
    "breakfast": {"tin": "tomato_paste", "egg": "egg"},
}
SHELF_GOALS = {
    shelf: {
        f"fetch_{key}_{side}": (item, side)
        for key, item in items.items()
        for side in (("bowl", "right") if shelf == "fruit" else ENDS)
    }
    for shelf, items in SHELVES.items()
}
for task, foods in fruit_bowl.MEALS.items():
    if task in fruit_bowl.LEFT:
        SHELF_GOALS.setdefault("fruit_sort", {})[task] = (foods[0], "bowl")
        continue
    SHELF_GOALS[
        "breakfast_table" if task == fruit_bowl.BREAKFAST else task.removeprefix("prepare_")
    ] = {task: (foods[0], "bowl")}
GOALS = {goal: pair for goals in SHELF_GOALS.values() for goal, pair in goals.items()}
LABELS = {
    MILK: "milk",
    "salad_tomato": "tomato",
    "baby_food_jar": "baby food jar",
    "plum": "plum",
    "lime": "lime",
    "egg": "egg",
    "tomato_paste": "tomato paste tin",
}
TASKS = {
    goal: f"Open the refrigerator, take out the {LABELS[item]} and "
    + (
        "put it in the bowl on the dining table."
        if side == "bowl"
        else f"set it on the dining table to the {side} of the napkin dispenser."
    )
    for goal, (item, side) in GOALS.items()
}


TASKS.update(fruit_bowl.INSTRUCTIONS)


def goals(shelf="groceries"):
    if shelf not in SHELF_GOALS:
        raise ValueError("Unknown refrigerator shelf setup")
    return tuple(SHELF_GOALS[shelf])


def target(side):
    return [ENDS["left" if side == "bowl" else side], 0.05, 0.766]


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


# A ten-seed cycle covers both swing directions and every cabinet format.
MODELS = (
    "column",
    "top_freezer",
    "bottom_freezer",
    "french_door",
    "four_door",
    "side_by_side",
    "retro",
    "panel_ready",
    "undercounter",
    "multi_zone",
)


def handle_layout(model):
    """Describe the fresh-food handles as seen from the aisle."""
    joints = ra.load("refrigerator_" + model).joints
    if any(j.name == "door_right" for j in joints):
        return "paired"
    door = next(j for j in joints if j.name == "door")
    return "left" if door.handle[0] < door.pivot[0] else "right"


def opening(name):
    """The fresh-food compartment is on the right in a side-by-side."""
    return int(name == "refrigerator_side_by_side")


def arrange(layout, name):
    """Fit the appliance in the back run and return shelf height and approach distances."""
    if name != COLD and name not in {"refrigerator_" + key for key in MODELS}:
        raise ValueError("Unknown Home kitchen refrigerator")
    cold = layout[COLD]
    if name == COLD:
        return cold, 0.837, 0.195, 0.204
    asset = ra.simulation_asset(name)
    cold = replace(cold, asset=asset)
    if name == "refrigerator_column":
        return cold, 0.837, 0.195, 0.204
    variant = name.removeprefix("refrigerator_")
    right = opening(name)
    j = asset.joints[right]
    sign = -j.axis[2]
    radius = abs(j.handle[0] - j.pivot[0])
    split = any(k.name == "door_right" for k in asset.joints)
    # Fix the front plane so a wider cabinet grows toward the back wall.
    # Split leaves need a closer base alignment and a wider opening angle.
    offset = 0.176 if split else 0.204
    retreat = 0.27 if radius > 0.55 else 0.195
    x = X - sign * offset - j.handle[0]
    y = 1.546 + next(p for p in asset.parts if p.name == "cap").size[1] / 2
    z = 0.0
    if variant == "undercounter":
        stand = layout["fridge_stand"] = ra.Place("fridge_stand", ra.load("end_table"), (x, y, 0.0))
        z = stand.bounds[1, 2]

    # Keep countertop objects on the same modules when rearranging the run.
    def shift(keys, dx):
        for k in keys:
            p = layout[k]
            layout[k] = replace(p, center=tuple(np.array(p.center) + [dx, 0, 0]))

    if split:
        shift(["cabinet", "microwave"], -2.535 - layout["cabinet"].center[0])
        shift(
            ["worktop_spacer_70mm"],
            (-2.18 if right else -1.18) - layout["worktop_spacer_70mm"].center[0],
        )
    elif sign < 0:
        shift(["cabinet", "microwave"], -1.92 - layout["cabinet"].center[0])
        shift(["dishwasher", "dish_soap", "kitchen_towel"], -2.53 - layout["dishwasher"].center[0])
        shift(["worktop_spacer_70mm"], -0.58 - layout["worktop_spacer_70mm"].center[0])
    else:
        shift(["worktop_spacer_70mm"], -2.74 - layout["worktop_spacer_70mm"].center[0])
        shift(["cabinet", "microwave"], 0.003)
    # Move a removable shelf to a reachable height with headroom for
    # the wrist. Where a freezer divider is already high enough use it.
    parts = []
    shelf = 0.837
    if variant in ("retro", "undercounter"):
        shelf = 0.793 if variant == "retro" else 0.688
    floor = next((p for p in asset.parts if p.name == "floor_partition"), None)
    on_floor = floor and floor.center[2] > 0.78
    if on_floor:
        shelf = floor.center[2] + floor.half[2]
    shelves = [p for p in asset.parts if p.collision and p.name.startswith("shelf_")]
    pick = min(shelves, key=lambda p: abs(p.center[2] + z - shelf))
    removed = set()
    for p in asset.parts:
        group = next(
            (b for b in shelves if p.name == b.name or p.name.startswith(b.name + "_")), None
        )
        if group:
            if group == pick and not on_floor:
                p = replace(
                    p,
                    center=(
                        p.center[0],
                        p.center[1] - 0.024,
                        shelf - z - group.half[2] + p.center[2] - group.center[2],
                    ),
                )
            elif shelf - 0.08 < group.center[2] + z < shelf + 0.66:
                removed.add(group.name)
                continue
        parts.append(p)
    asset = replace(
        asset,
        parts=tuple(parts),
        sites=tuple(site for site in asset.sites if site.part not in removed),
    )
    return replace(cold, asset=asset, center=(x, y, z)), shelf, retreat, offset


def stock(s, layout, sign, split, jitter):
    """One arrangement for every instruction at a given start."""
    outer = 0.246 if split else 0.345
    shelf = next(key for key, tasks in SHELF_GOALS.items() if s.task in tasks)
    if s.task in fruit_bowl.MEALS:
        shelf = "fruit"
    s.items = tuple(dict.fromkeys((MILK, *SHELVES[shelf].values())))
    # Keep the taller tin clear of the wrist when reaching down for the egg.
    spacing = 0.080 if shelf == "breakfast" else 0.047
    for i, name in enumerate(s.items):
        asset = ra.reference(MILK) if name == MILK else ra.load(name, fidelity="L1")
        x = X - sign * (outer + (0, spacing, -0.047)[i]) + jitter
        # Leave room for the wrist above the front row. Freezer dividers
        # start farther back than the movable glass shelves.
        depth = 1.804 if split else 1.766
        front = 1.671 if split else 1.646
        layout[name] = ra.Place(name, asset, (x, depth if i == 0 else front, s.shelf))

    # Surrounding groceries stay on the shelves like the rest of the room props.
    # Keep a clear corridor in front of the back row for fingers and wrist.
    extras = {
        "groceries": ("water_bottle", "tomato_paste", "plum", "lime"),
        "fruit": ("water_bottle", "tomato_paste", "salad_tomato", "baby_food_jar"),
        "breakfast": ("water_bottle", "baby_food_jar", "plum", "lime"),
    }[shelf]
    s.stock = s.items + extras
    for i, name in enumerate(extras):
        asset = ra.reference(name) if i == 0 else ra.load(name, fidelity="L1")
        x = X - sign * (outer + 0.164 - 0.085 * i)
        layout[name] = ra.Place(name, asset, (x, 1.93, s.shelf))

    if shelf == "fruit":
        s.surface = "bowl"
        s.items += ("bowl",)
        layout["bowl"] = ra.Place("bowl", ra.load("bowl", fidelity="L1"), tuple(target("bowl")))
    if shelf == "breakfast":
        return  # Keep the requested egg unambiguous.

    # A row of eggs sits on the next lower shelf where one is fitted.
    cold = layout[COLD]
    for part in cold.asset.parts:
        if not part.collision or not part.name.startswith("shelf_"):
            continue
        center = cold.root[:3, 3] + part.center
        top = center[2] + part.half[2]
        if top > s.shelf - 0.12:
            continue
        egg = ra.load("egg", fidelity="L1")
        for i in range(3):
            key = f"fridge_egg_{i + 1}"
            layout[key] = ra.Place(key, egg, (center[0] + (i - 1) * 0.061, 1.74, top))
            s.stock += (key,)
        break


def setup(s, layout, park, rig, dt, refrigerator, stocked):
    rng = np.random.default_rng(s.seed)
    # Move the freestanding drawers down the same wall to clear the elbow sweep.
    pantry = layout["pantry_drawers"]
    composite = s.task in fruit_bowl.MEALS
    if composite:
        if not stocked or refrigerator not in (None, fruit_bowl.MODEL):
            raise ValueError("Meal preparation requires the stocked column refrigerator")
        refrigerator = fruit_bowl.MODEL
    name = refrigerator or "refrigerator_" + MODELS[s.seed % len(MODELS)]
    original = name in (COLD, "refrigerator_column")
    clearance = [0, 0.42, 0] if original else [0.046, 0.495, 0]
    layout[pantry.name] = replace(pantry, center=tuple(np.array(pantry.center) - clearance))
    cold, s.shelf, retreat, offset = arrange(layout, name)
    s.leaf = opening(name)
    joint = cold.asset.joints[s.leaf]
    sign = -joint.axis[2]

    def reflect(q):
        # Mirror the odd arm axes about the sagittal plane for right hinges.
        return q if sign == 1 else q * np.array([1, -1, 1, -1, 1, -1, 1, -1])

    # Configure a stay-open friction hinge, retaining the return spring.
    joint = replace(joint, resistance=0.92)
    cold = layout[COLD] = replace(
        cold,
        asset=replace(
            cold.asset,
            joints=tuple(joint if j.name == joint.name else j for j in cold.asset.joints),
            parts=tuple(
                b for b in cold.asset.parts if not original or not b.name.startswith("shelf_2")
            ),
            sites=tuple(
                site for site in cold.asset.sites if not original or site.part != "shelf_2"
            ),
        ),
    )
    s.door = joint
    split = any(j.name == "door_right" for j in cold.asset.joints)
    # Preserve the original carton jitter stream for exact replay.
    carton_jitter = rng.uniform(-0.009, 0.009)
    if stocked:
        stock(s, layout, sign, split, rng.uniform(-0.003, 0.003))
        if composite:
            fruit_bowl.stock(s, layout, rng)
    else:
        if s.item != MILK:
            raise ValueError("Legacy refrigerator recordings only support milk")
        distance = offset + (0.075 if split else 0.136)
        pickup = (-2.046 if original else X - sign * distance) + carton_jitter
        s.items = (MILK,)
        layout[MILK] = ra.Place(MILK, ra.reference(MILK), (pickup, 1.663, s.shelf), 0.0)
    obj = layout[s.item]
    pickup = obj.center[0]
    height, width, squeeze = GRIP_HEIGHT, 0.036, 4.5
    if s.item != MILK:
        sites = counter.sites(obj)
        height = sites["left_side"][2] - s.shelf
        width = np.linalg.norm(sites["left_side"] - sites["right_side"]) / 2
        squeeze = 1.0
    base = layout[park.name] = replace(park, center=(X, Y, 0.0))
    s.arm = mount_tree(base, rig, parked=True)
    s.model = s.arm.physics
    s.jaws = [10, 11]
    s.pull = next(part for part in cold.asset.parts if part.name == joint.name + "_pull")
    s.cold = cold
    s.support = COLD
    s.places = tuple(layout.values())
    s.destination_bounds = layout[TABLE].bounds
    s.moves = []

    def pose(q, y=Y, yaw=0.0, gap=0.022):
        return np.r_[ra.robots.wheel_angles(base.asset, y - Y, yaw), q, gap - 0.038, 0.038 - gap]

    def move(q, n, g=0):
        if not original:
            start = s.moves[-1][0] if s.moves else s.start
            # Peak slope of the quintic time law is 1.875.
            duration = 1.875 * np.max(abs(q[2:10] - start[2:10]) / s.model.speed[2:10])
            n = max(n, 25 * int(np.ceil(duration / (25 * dt * 0.95))))
        s.moves.append((q, n, g))

    def hand(t, extra=0):
        point = (cold.root @ joint.transform(t) @ np.r_[joint.handle, 1])[:3]
        return aim(
            sign * (X - point[0]),
            point[1] - (Y - retreat * t),
            point[2] if original else 1.011,
            t
            - np.pi / 2
            + 0.43
            + extra
            + (0.105 * max(0, 1 - t / 0.45) if split else 0)
            - (max(0, t - 1.13) if stocked else 0),
            0.32,
            -1,
        )

    def away(f, d):
        f = f.copy()
        f[0] -= d * f[2]
        return f

    q = solve(s, hand(0), np.array([0.13, -0.63, 1.1, 0.55, 0.04, 1.0, 0.57, 0.73]))
    s.start = pose(reflect(solve(s, away(hand(0), 0.095), q)))
    move(pose(reflect(q)), 250)
    move(pose(reflect(q), gap=0.01), 100, 2 if original else 1.5)
    # Split doors need more clearance for the wrist. Stop before the bar
    # runs out of the pads on the last part of the arc.
    arc = np.arange(1, 24 if split else 21) / 20
    if split and stocked:
        arc = np.r_[arc, 1.2, 1.25, 1.3, 1.35 if s.leaf else 1.31]
    for t in arc:
        q = solve(s, hand(t), q)
        y = Y - retreat * t
        move(pose(reflect(q), y, gap=0.01), 100 if t < 0.85 else 175, 2 if original else 1.5)
    move(pose(reflect(q), y), 100)
    withdraw = solve(s, away(hand(t), 0.08), q)
    move(pose(reflect(withdraw), y), 200)
    g = s.arm.coordinates("grasp")[2:10]
    carry = s.arm.coordinates("carry")[2:10]

    def openpose(q, y):
        return pose(q, y, gap=0.039)

    move(openpose(reflect(withdraw), 0.615), 250)
    # Fold the wrist clear of the open door before driving up to the shelf.
    move(
        openpose(
            reflect(np.array([0.151, 0.270, -0.183, 1.339, -0.703, 1.254, 1.141, 0.201])), 0.615
        ),
        525,
    )
    move(openpose(carry, 0.615), 525)
    if composite:
        approach = s.moves[-4:]
        fruit_bowl.trajectory(s, layout, pose, move, carry, g)
        # Return through the folded configuration. Change the approach angle
        # for the opposite load on the wrist while pushing the door shut.
        for i in range(3):
            move(approach[2 - i][0], approach[3 - i][1])
        t = 0.9835
        q = solve(s, away(hand(t, 0.045), 0.004), q)
        move(pose(q, Y - retreat * t, gap=0.020), 225)
        move(pose(q, Y - retreat * t, gap=0.01), 125, 2)
        for t in np.arange(19, -1, -1) / 20:
            q = solve(s, away(hand(t, 0.045 * min(1, t / 0.5)), 0.004), q)
            move(pose(q, Y - retreat * t, gap=0.01), 100 if t < 0.8 else 175, 2)
        move(pose(q), 125)
        move(s.start, 250)
        move(s.start, 150)
    else:
        # Unfold before advancing so the forearm clears the outer grocery.
        # The short cabinets need a closer approach to clear the door rack.
        if stocked and s.item == s.items[1] and not name.endswith(("retro", "undercounter")):
            y = 0.695 if name == "refrigerator_column" else 0.615
        move(openpose(carry, y), 250)
        reach = 0.53
        # Keep the elbow outside short openings by reaching from farther back.
        reach_in = (
            0.68
            if name.endswith("undercounter")
            else 0.605
            if name.endswith(("retro", "top_freezer"))
            else reach
        )
        # The milk sits behind the two shorter groceries. Keep the elbow
        # outside the door frame and lift the carton above both before reversing.
        back_row = stocked and s.item == MILK
        if stocked and s.item != MILK:
            reach_in = max(reach_in, 0.605 if not name.endswith("undercounter") else 0.69)
        if back_row:
            reach_in = 0.77 if split else 0.715
            height = 0.166
        load = (obj.center[1] if stocked else 1.665) - reach_in
        grab = solve(s, aim(sign * (X - pickup), reach_in, s.shelf + height), g)
        grab = reflect(grab)
        high = grab.copy()
        high[0] += 0.091 if back_row else 0.065 if name.endswith("undercounter") else 0.078
        move(openpose(high, y), 275)
        move(openpose(high, load), 500)
        move(openpose(grab, load), 275)
        move(pose(grab, load, gap=width), 100, squeeze)
        move(pose(high, load, gap=width), 275, squeeze)
        pivot = 0.87 if sign < 0 else 0.81
        withdraw_y = 0.72 if name.endswith("undercounter") or back_row else pivot
        move(pose(high, withdraw_y, gap=width), 525, squeeze)
        if withdraw_y != pivot:
            raised = high.copy()
            raised[0] += 0.105 if name.endswith("undercounter") else 0.015
            move(pose(raised, withdraw_y, gap=width), 350, squeeze)
            move(pose(carry, withdraw_y, gap=width), 475, squeeze)
        move(pose(carry, pivot, gap=width), 300, squeeze)
        # After turning, the chassis origin is 2 axle offsets farther south.
        end = 2 * pivot - (0.05 + reach + 2 * s.arm.rig.interaction_points()["left_axle"][1])
        x, _, z = target(s.landmark)
        drop = 0.048 if s.landmark == "bowl" else 0.003
        release = solve(s, aim(x - X, reach, z + height + drop), g)
        above = release.copy()
        # Keep the carton above the napkin dispenser until the wrist clears it.
        above[0] += 0.102 if original else 0.122
        move(pose(carry, pivot, -sign * np.pi, width), 1050, squeeze)
        move(pose(above, end, -sign * np.pi, width), 400, squeeze)
        move(pose(release, end, -sign * np.pi, width), 300, squeeze)
        move(pose(release, end, -sign * np.pi, 0.039), 100)
        move(pose(above, end, -sign * np.pi, 0.039), 300)
    s.steps = sum(n for _, n, _ in s.moves)
    # Four deliveries keep seven dynamic bodies in contact for 138.5 s.
    # Reduce cumulative rest drift while preserving earlier capture settings.
    s.drive = Drive(
        s,
        [cold, layout[TABLE], *(layout[k] for k in s.items)],
        dt,
        iterations=16 if s.task in fruit_bowl.LEFT else 12,
    )
    s.drive.destination = TABLE
    s.world = s.drive.world
    s.contact_parts = tuple(name for name, _ in s.arm._pads())
    s.initial = s.world.state_dict()


def score(s, data):
    """Require a closed start, a handle pull, a free grocery and a stable release."""
    from .drive import odometry
    from .outcomes import WINDOW, _clear, _first

    if s.task in fruit_bowl.MEALS:
        return fruit_bowl.score(s, data)

    _, yaw, wheels, travel, residual, invalid = odometry(s, data)
    angle = data["door_q"]
    i = s.items.index(s.item)
    grip = data["jaw_n"][:, i]
    held = (grip > 0.2).all(axis=1) & (data["support_n"][:, i] < 0.1)
    pos = data["position"][:, i]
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
            destination="bowl" if s.landmark == "bowl" else TABLE,
            door_deg=float(np.rad2deg(angle.max())),
            peak_rise_m=float(rise.max()),
            final_delta_m=(pos[-1] - pos[0]).tolist(),
        )

    if invalid:
        return outcome("inconsistent_wheel_motion")
    for k, name in enumerate(s.items):
        if k != i and (
            np.linalg.norm(data["position"][:, k] - data["position"][0, k], axis=1).max() > 0.005
            or (data["jaw_n"][:, k] > 0.1).any()
        ):
            return outcome("disturbed_" + name)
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
        or not (data["support_n"][1:opened, i] > 0.1).any()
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
    upright = (data["rotation"][:, i] @ data["rotation"][0, i].T)[:, 2, 2] > 0.985
    height = rise + (s.shelf - 0.766)
    supported = data["table_support_n"][:, i] > 0.1
    if s.landmark == "bowl":
        b = s.items.index("bowl")
        bowl = data["position"][:, b]
        objects = {p.name: p.asset for p in s.places}
        bottom, _, inner = objects["bowl"].radial.sections[0]
        offset = np.linalg.norm(pos[:, :2] - bowl[:, :2], axis=1)
        supported = (
            ~supported
            & (data["table_support_n"][:, b] > 0.1)
            & (data["bowl_support_n"][:, i] > 0.1)
            & (offset + objects[s.item].radial.foot < inner)
        )
        height -= bottom + bowl[:, 2] - bowl[0, 2]
    settled = (
        supported
        & (grip == 0).all(axis=1)
        & (dist < 0.02)
        & (abs(height) < 0.002)
        & upright
        & stopped
    )
    if not settled[-WINDOW:].all() or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001:
        return outcome("not_settled_in_bowl" if s.landmark == "bowl" else "not_settled_on_table")
    events["settled"] = _first(settled, arrival)
    if not _clear(s, data):
        return outcome("scenery_overlap")
    return outcome()
