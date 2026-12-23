"""Multi-trip meal preparation in a single Home Kitchen simulation."""

from dataclasses import replace
from itertools import combinations

import numpy as np
import roboassets as ra

from . import counter

TASK = "prepare_fruit_bowl"
SALAD = "prepare_salad_bowl"
BREAKFAST = "prepare_breakfast"
MEALS = {
    TASK: ("lime", "plum", "apple"),
    SALAD: ("lime", "salad_tomato", "apple"),
    BREAKFAST: ("milk_carton", "egg", "plum"),
}
CENTER = (-1.385, -0.04, 0.766)
MODEL = "refrigerator_column"
INSTRUCTION = (
    "Take the lime, plum and apple from the refrigerator, put all three in the bowl "
    "on the dining table, then close the refrigerator."
)


INSTRUCTIONS = {
    TASK: INSTRUCTION,
    SALAD: "Put the lime, tomato and small apple from the refrigerator in the salad bowl on the dining table, then close the refrigerator.",
    BREAKFAST: "Bring breakfast from the refrigerator. Set the milk on the right of the dining table, put the egg and plum in the bowl and close the refrigerator.",
}


# Pair assignments share the same reset. Left and right face the dining table.
RIGHT_CENTER = (-1.815, -0.04, 0.766)
PRODUCE = ("lime", "plum", "apple", "salad_tomato")
LEFT = {}
for pair in combinations(PRODUCE, 2):
    left = [item.removeprefix("salad_") for item in pair]
    right = [item.removeprefix("salad_") for item in PRODUCE if item not in pair]
    key = f"sort_{left[0]}_{left[1]}_left"
    LEFT[key] = pair
    MEALS[key] = PRODUCE
    INSTRUCTIONS[key] = (
        f"Take the fruit from the refrigerator. Put the {left[0]} and {left[1]} in the left "
        f"bowl and the {right[0]} and {right[1]} in the right bowl as you face the dining "
        "table. Close the refrigerator."
    )


def vessel(task, item):
    if task in LEFT and item not in LEFT[task]:
        return "right_bowl"
    return "bowl"


def _size(name, radial, vertical):
    """Resize revolved RoboAssets parts and their L1 solids at constant density."""
    asset = ra.load(name, fidelity="L1")
    parts = tuple(
        replace(
            p,
            center=tuple(np.array(p.center) * [radial, radial, vertical]),
            size=(p.size[0] * radial, p.size[1] * vertical),
            profile=tuple((r * radial, z * vertical) for r, z in p.profile),
            mass=p.mass * radial**2 * vertical,
            bevel=p.bevel * min(radial, vertical),
        )
        for p in asset.parts
    )
    spec = asset.radial
    solid = replace(
        spec,
        foot=spec.foot * radial,
        sections=tuple((z * vertical, r * radial, inner * radial) for z, r, inner in spec.sections),
    )
    return replace(asset, parts=parts, radial=solid)


def pickup_order(task, seed):
    """Clear the two front slots before retrieving produce from the rear."""
    if task == BREAKFAST:
        return MEALS[task]
    if task in LEFT:
        a, b, c, d = PRODUCE
        return ((a, b, c, d), (b, a, d, c), (c, d, a, b), (d, c, b, a))[seed % 4]
    a, b, c = MEALS[task]
    return ((a, b, c), (b, a, c), (a, c, b), (c, b, a))[seed % 4]


def stock(s, layout, rng):
    def substitute(key, new):
        old = layout.pop(key)
        layout[new] = ra.Place(new, ra.load(new, fidelity="L1"), old.center)
        s.stock = tuple(n for n in s.stock if n != key and n != new) + (new,)

    if s.task == BREAKFAST:
        for key in tuple(layout):
            if key.startswith("fridge_egg_"):
                del layout[key]
                s.stock = tuple(n for n in s.stock if n != key)
        substitute("lime", "egg")
        s.items = ("tomato_paste", "plum", "egg", "bowl", "milk_carton")
    else:
        # Small apple and plum share the same skin profile and grasp latitude.
        apple = replace(_size("apple", 0.71, 0.71), sites=layout["plum"].asset.sites)
        layout["apple"] = ra.Place(
            "apple", apple, (-2.025 + rng.uniform(-0.01, 0.01), 1.75, s.shelf)
        )
        milk = layout["milk_carton"]
        # The wrist sweeps past the original carton when taking the fourth
        # fruit. Place the carton alongside the eggs on the lower shelf.
        carton = (
            (-2.29, 1.805, layout["fridge_egg_1"].center[2])
            if s.task in LEFT
            else (-2.22, 1.805, s.shelf)
        )
        layout[milk.name] = replace(milk, center=carton)
        s.stock += ("apple",)
        if s.task == SALAD:
            substitute("plum", "salad_tomato")
        s.items = ("tomato_paste", MEALS[s.task][1], "lime", "bowl", "apple")
        if s.task in LEFT:
            # The fourth pickup uses the rear row, beyond the two front grasps.
            layout["salad_tomato"] = replace(layout["salad_tomato"], center=(-2.123, 1.75, s.shelf))
            s.items += ("salad_tomato", "right_bowl")
            layout["right_bowl"] = ra.Place("right_bowl", _size("bowl", 2.14, 1.0), RIGHT_CENTER)
        slots = [layout[name].center for name in MEALS[s.task]]
        for name, point in zip(pickup_order(s.task, s.seed), slots, strict=True):
            layout[name] = replace(layout[name], center=point)
    layout["bowl"] = ra.Place("bowl", _size("bowl", 2.14, 1.0), CENTER)
    napkin = layout["napkin_dispenser"]
    layout[napkin.name] = replace(
        napkin,
        center=(-1.76, -0.39 if s.task in LEFT else -0.27, napkin.center[2])
        if s.task == BREAKFAST or s.task in LEFT
        else (-1.76, -0.09, napkin.center[2]),
    )


def trajectory(s, layout, pose, move, carry, grasp):
    """Return along the same wheel path with the gripper empty after each delivery."""
    from .fridge import X, aim, solve

    pivot = 0.81
    offsets = ((-0.044, 0.021), (0.044, 0.021), (0, -0.05))
    if s.task == BREAKFAST:
        offsets = ((-1.87 - CENTER[0], 0.05 - CENTER[1]), (-0.044, 0), (0.044, 0))
    order = pickup_order(s.task, s.seed)
    if s.task in LEFT:
        # Stagger the two releases to leave room for the fingers. Allow for
        # the small positive X tracking error when reaching the right bowl.
        landing = {
            "bowl": iter(((-0.038, 0.016), (0.038, -0.016))),
            "right_bowl": iter(((-0.043, 0.016), (0.031, -0.016))),
        }
        offsets = []
        for name in order:
            destination = vessel(s.task, name)
            dx, dy = next(landing[destination])
            offsets.append((layout[destination].center[0] - CENTER[0] + dx, dy))
    for name, (dx, dy) in zip(order, offsets, strict=True):
        obj = layout[name]
        x, y, z = obj.center
        milk = name == "milk_carton"
        if milk:
            height, width, reach, force = 0.166, 0.036, 0.715, 4.5
        else:
            sites = counter.sites(obj)
            height = sites["left_side"][2] - z
            width = np.linalg.norm(sites["left_side"] - sites["right_side"]) / 2
            reach = 0.69 if y > 1.7 else 0.605
            force = 1
        approach = 0.695 if x < -2.05 else 0.745
        load = y - reach
        grab = solve(s, aim(X - x, reach, z + height), grasp)
        high = grab.copy()
        high[0] += 0.091 if milk else 0.078
        move(pose(carry, approach, gap=0.039), 250)
        move(pose(high, approach, gap=0.039), 275)
        move(pose(high, load, gap=0.039), 500)
        move(pose(grab, load, gap=0.039), 275)
        move(pose(grab, load, gap=width), 100, force)
        move(pose(high, load, gap=width), 275, force)
        move(pose(high, 0.72 if milk else pivot, gap=width), 525, force)
        if milk:
            raised = high.copy()
            raised[0] += 0.015
            move(pose(raised, 0.72, gap=width), 350, force)
            move(pose(carry, 0.72, gap=width), 475, force)
        move(pose(carry, pivot, gap=width), 300, force)
        # Rotate around the axle, then drive to a distinct landing in the bowl.
        reach = 0.53
        end = 2 * pivot - (
            CENTER[1] + dy + reach + 2 * s.arm.rig.interaction_points()["left_axle"][1]
        )
        release = solve(
            s,
            aim(CENTER[0] + dx - X, reach, CENTER[2] + height + (0.003 if milk else 0.048)),
            grasp,
        )
        above = release.copy()
        above[0] += 0.102
        move(pose(carry, pivot, -np.pi, width), 1050, force)
        move(pose(above, end, -np.pi, width), 425, force)
        move(pose(release, end, -np.pi, width), 300, force)
        move(pose(release, end, -np.pi, 0.039), 100)
        move(pose(above, end, -np.pi, 0.039), 300)
        move(pose(carry, pivot, -np.pi, 0.039), 425)
        move(pose(carry, pivot, gap=0.039), 1050)
        move(pose(carry, 0.615, gap=0.039), 325)


def score(s, data):
    """Recover deliveries from contact, support and measured motion."""
    from .drive import odometry
    from .outcomes import WINDOW, _clear, _first

    _, yaw, wheels, travel, residual, invalid = odometry(s, data)
    angle = data["door_q"]
    events = {}
    foods = MEALS[s.task]

    def result(error=None):
        return dict(
            activity=s.task,
            passed=error is None,
            failure=error,
            events=events,
            travel_m=float(abs(np.diff(travel)).sum()),
            wheel_rad=wheels[-1].tolist(),
            odometry_error_m=float(residual.max()),
            destination="two_bowls" if s.task in LEFT else "bowl",
            **(
                dict(destinations={food: vessel(s.task, food) for food in foods})
                if s.task in LEFT
                else {}
            ),
            door_deg=float(np.rad2deg(angle.max())),
            final_door_deg=float(np.rad2deg(angle[-1])),
        )

    if invalid:
        return result("inconsistent_wheel_motion")
    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    pos = data["position"]
    jaw = data["jaw_n"]
    for i, name in enumerate(s.items):
        if name not in foods and (
            np.linalg.norm(pos[:, i] - pos[0, i], axis=1).max() > 0.005 or (jaw[:, i] > 0.1).any()
        ):
            return result("disturbed_" + name)
    pull = (data["handle_n"] > 0.2).all(axis=1)
    touch = _first(pull)
    if angle[0] > 0.001 or touch is None or angle[:touch].max() > 0.08:
        return result("no_handle_grasp")
    events["handle"] = touch
    opened = _first(angle > 0.9, touch)
    if opened is None or (pull & (angle > 0.6) & (angle < 0.9)).sum() < WINDOW:
        return result("no_opening")
    events["opened"] = opened
    stopped = (abs(data["v"][:, :2]) < 0.04).all(axis=1)
    assets = {p.name: p.asset for p in s.places}
    bottom, _, inner = assets["bowl"].radial.sections[0]
    inner *= np.cos(np.pi / assets["bowl"].radial.sides)
    for container in sorted({vessel(s.task, food) for food in foods}):
        if not (data["table_support_n"][-WINDOW:, s.items.index(container)] > 0.1).all():
            return result("unsupported_" + container)
    trips = []
    for name in foods:
        i = s.items.index(name)
        held = (
            (jaw[:, i] > 0.2).all(axis=1)
            & (data["support_n"][:, i] < 0.1)
            & (data["item_support_n"][:, i] < 0.1)
        )
        lift = _first(held & (pos[:, i, 2] - pos[0, i, 2] > 0.055), opened)
        if lift is None:
            return result("no_lift_" + name)
        trips.append((lift, name, held))

    returned = opened
    for lift, name, held in sorted(trips):
        i = s.items.index(name)
        p = pos[:, i]
        if (
            lift <= returned
            or (jaw[:returned, i] > 0.1).any()
            or np.linalg.norm(p[:returned] - p[0], axis=1).max() > 0.005
            or not (data["support_n"][returned:lift, i] > 0.1).any()
            or abs(yaw[lift]) > 0.04
        ):
            return result("invalid_pickup_" + name)
        events[name + "_lift"] = lift
        clear = _first((p[:, 1] < 1.47) & (p[:, 2] - p[0, 2] > 0.05), lift)
        if clear is None or abs(yaw[lift:clear]).max() > 0.04:
            return result("blocked_exit_" + name)
        events[name + "_extracted"] = clear
        milk = name == "milk_carton"
        container = vessel(s.task, name)
        b = s.items.index(container)
        bowl = pos[:, b]
        on_table = data["table_support_n"][:, b] > 0.1
        target = [-1.87, 0.05] if milk else bowl[:, :2]
        dist = np.linalg.norm(p[:, :2] - target, axis=1)
        arrived = _first(
            (abs(abs(yaw) - np.pi) < 0.025) & stopped & (dist < (0.03 if milk else inner)) & held,
            clear,
        )
        if arrived is None or not held[lift : arrived + 1].all():
            return result("missed_delivery_" + name)
        events[name + "_arrived"] = arrived
        height = p[:, 2] - p[0, 2] + s.shelf - CENTER[2]
        support = data["table_support_n"][:, i] > 0.1
        radius = 0.02
        if not milk:
            support = ~support & on_table & (data[container + "_support_n"][:, i] > 0.1)
            height -= bottom + bowl[:, 2] - bowl[0, 2]
            radius = inner - assets[name].radial.foot
        stable = (
            (dist < radius)
            & (abs(height) < 0.002)
            & ((data["rotation"][:, i] @ data["rotation"][0, i].T)[:, 2, 2] > 0.985)
            & (jaw[:, i] == 0).all(axis=1)
            & support
        )
        settled = _first(stable & stopped, arrived)
        if (
            settled is None
            or not stable[-WINDOW:].all()
            or (dist[settled:] >= radius).any()
            or (jaw[settled:, i] > 0.1).any()
            or np.ptp(p[-WINDOW:], axis=0).max() > 0.001
        ):
            return result("lost_placement_" + name)
        events[name + "_settled"] = settled
        returned = _first((abs(yaw) < 0.025) & stopped, settled)
        if returned is None:
            return result("no_return_" + name)
        events[name + "_returned"] = returned
    if angle[opened:returned].min() < 0.87:
        return result("door_closed_early")
    regrasp = _first(pull, returned)
    if regrasp is None or angle[regrasp] < 0.87:
        return result("no_handle_regrasp")
    events["regrasp"] = regrasp
    closing = pull[regrasp:] & (angle[regrasp:] > 0.2) & (angle[regrasp:] < 0.8)
    closed = _first(angle < 0.02, regrasp)
    if closed is None or closing.sum() < WINDOW or (angle[closed:] > 0.025).any():
        return result("door_not_closed")
    events["closed"] = closed
    if (data["handle_n"][-WINDOW:] > 0.1).any() or not stopped[-WINDOW:].all():
        return result("not_released")
    if not _clear(s, data, moving=foods):
        return result("scenery_overlap")
    return result()
