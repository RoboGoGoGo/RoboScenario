"""Transfer groceries between an open storage compartment and the island."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from ..asset_arm import mount_tree
from . import counter
from .drive import ISLAND, Drive
from .fridge import aim, solve

# Names in the Home room, open travel (m or rad), landing y and shelf height (m).
FIXTURES = {
    "drawer": ("drawers", 0.385, 1.445, 0.6376666666666667),
    "cabinet": ("cabinet_2", 1.46, 1.587, 0.49),
    "fridge": ("refrigerator", 1.46, 1.645, 0.837),
}
PAIRS = (("jar", "tin"), ("lime", "plum"))
PROFILES, ITEMS, GOALS, TASKS = {}, {}, {}, {}
for fixture in FIXTURES:
    for pair in PAIRS:
        for key in pair:
            name = counter.NAMES.get(key, key)
            for side in ("left", "right"):
                for verb, instruction in {
                    "stow": f"Take the {name} from the island and put it on the {side} inside the open {fixture}.",
                    "retrieve": f"Take the {name} out of the open {fixture} and put it on the {side} of the island.",
                }.items():
                    profile = f"{verb}_{fixture}"
                    task = f"{profile}_{key}_{side}"
                    TASKS[task] = instruction
                    PROFILES[task] = profile
                    ITEMS[task] = pair
                    GOALS[task] = (counter.OBJECTS[key], side)


def goals(profile, keys):
    if (
        not isinstance(keys, (list, tuple))
        or tuple(keys) not in PAIRS
        or profile not in PROFILES.values()
    ):
        raise ValueError("Choose a storage transfer and a supported pair of groceries")
    return tuple(k for k in TASKS if PROFILES[k] == profile and ITEMS[k] == tuple(keys))


def arrange(layout, kind):
    # Exchange equally wide modules so each opening faces the same island bay.
    name, opening, _, _ = FIXTURES[kind]
    bay, fixture = layout["cabinet_2"], layout[name]
    layout[bay.name] = replace(bay, center=fixture.center)
    asset = fixture.asset
    if kind == "cabinet":
        # Mount the adjustable shelf flush with the front of the open bay.
        asset = replace(
            asset,
            parts=tuple(
                replace(b, center=(0.0, -0.033, 0.481)) if b.name == "shelf_0" else b
                for b in asset.parts
            ),
        )
    if kind == "fridge":
        for prop in ("cortado_mug", "coffee_grinder", "espresso_beans"):
            item = layout[prop]
            layout[prop] = replace(
                item, center=tuple(np.array(item.center) + np.array(fixture.center) - bay.center)
            )
        asset = ra.simulation_asset("refrigerator_column")
        joint = replace(asset.joints[0], resistance=1.0)
        asset = replace(
            asset,
            joints=(joint,),
            parts=tuple(b for b in asset.parts if not b.name.startswith("shelf_2")),
            sites=tuple(a for a in asset.sites if a.part != "shelf_2"),
        )
    layout[name] = replace(fixture, asset=asset, center=bay.center)
    return layout[name], opening


def positions(profile):
    """Return source and destination slots in the robot's left-to-right order."""
    verb, kind = profile.split("_")
    _, _, y, z = FIXTURES[kind]
    shelf = [(x, y, z) for x in (1.125 if kind == "cabinet" else 1.055, 1.235)]
    island = [(x, -0.485, 0.90) for x in (1.39, 1.005)]
    return (island, shelf) if verb == "stow" else (shelf, island)


def target(task):
    return positions(PROFILES[task])[1][int(GOALS[task][1] == "right")]


def setup(s, layout, park, rig, dt):
    verb, kind = s.storage.split("_")
    stow = verb == "stow"
    drawer = kind == "drawer"
    s.cold, opening = arrange(layout, kind)
    s.support = s.cold.name
    s.leaf = 2 if drawer else 0
    s.door = s.cold.asset.joints[s.leaf]
    s.pull = next(b for b in s.cold.asset.parts if b.name == s.door.name + "_pull")
    s.destination_bounds = layout[ISLAND].bounds
    source, _ = positions(s.storage)
    rng = np.random.default_rng(s.seed)
    for key, point in zip(s.items, source, strict=True):
        center = tuple(np.array(point) + np.r_[rng.uniform(-0.004, 0.004, 2), 0])
        layout[key] = ra.Place(key, ra.load(key, fidelity="L1"), center, 0.0)
    obj = layout[s.item]
    s.goal_position = np.array(target(s.task))
    x = 1.19
    pivot = 0.56
    axle = rig.interaction_points()["left_axle"][1]
    base = layout[park.name] = replace(
        park, center=(x, pivot + (axle if not stow else -axle), 0.0), yaw=0.0 if stow else np.pi
    )
    s.places = tuple(layout.values())
    s.arm = mount_tree(base, rig, parked=True)
    s.model = s.arm.physics
    s.jaws = [10, 11]
    sites = counter.sites(obj)
    height = sites["left_side"][2] - obj.center[2]
    width = np.linalg.norm(sites["left_side"] - sites["right_side"]) / 2
    carry = s.arm.coordinates("carry")[2:10]
    grasp = s.arm.coordinates("grasp")[2:10]
    wheels = np.zeros(2)
    s.start = np.r_[wheels, carry, 0.001, -0.001]
    s.moves = []

    def move(q, n, closed=False, travel=0.0, yaw=0.0):
        wheels[:] += ra.robots.wheel_angles(base.asset, travel, yaw)
        gap = width if closed else 0.039
        pose = np.r_[wheels, q, gap - 0.038, 0.038 - gap]
        start = s.moves[-1][0] if s.moves else s.start
        duration = 1.875 * np.max(abs(pose[2:10] - start[2:10]) / s.model.speed[2:10])
        n = max(n, 25 * int(np.ceil(duration / (25 * dt * 0.95))))
        s.moves.append((pose, n, closed))

    for pickup, point, inside in [(True, obj.center, not stow), (False, s.goal_position, stow)]:
        sign = 1 if inside else -1
        reach = (0.789 if kind == "cabinet" else 0.635) if inside else 0.53
        travel = sign * (point[1] - pivot) - axle - reach
        low = solve(
            s,
            aim(sign * (x - point[0]), reach, point[2] + height + (0 if pickup else 0.003)),
            grasp,
        )
        high = low.copy()
        high[0] += (0.26 if drawer else 0.069) if inside else 0.11
        if inside and not drawer:
            move(high, 475, not pickup)
            move(high, 500, not pickup, travel)
        else:
            move(carry, 425, not pickup, travel)
            move(high, 475, not pickup)
        move(low, 400, not pickup)
        move(low, 100, pickup)
        move(high, 400, pickup)
        if inside and not drawer:
            move(high, 500, pickup, -travel)
            move(carry, 475, pickup)
        else:
            move(carry, 475, pickup)
            move(carry, 425, pickup, -travel)
        if pickup:
            move(carry, 1050, True, yaw=-sign * np.pi)
    s.steps = sum(n for _, n, _ in s.moves)
    s.drive = Drive(s, [s.cold, layout[ISLAND], *(layout[k] for k in s.items)], dt)
    s.world = s.drive.world
    s.contact_parts = tuple(name for name, _ in s.arm._pads())
    s.initial = s.world.state_dict()
    s.initial["state"][s.world.key(s.support + "." + s.door.name, "q")] = opening
    s.world.restore(s.initial)


def score(s, data):
    """Require the selected grocery to travel in the jaws and rest on the requested surface."""
    from .drive import odometry
    from .outcomes import WINDOW, _clear, _first

    axle, yaw, wheels, travel, residual, invalid = odometry(s, data)
    i = s.items.index(s.item)
    pos = data["position"][:, i]
    rise = pos[:, 2] - pos[0, 2]
    jaws = data["jaw_n"][:, i]
    support = data["support_n"][:, i]
    island = data["island_support_n"][:, i]
    verb, kind = s.storage.split("_")
    stow = verb == "stow"
    events = {}

    def result(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            storage=s.storage,
            destination=s.support if stow else ISLAND,
            travel_m=float(abs(np.diff(travel)).sum()),
            turn_deg=float(np.rad2deg(yaw[-1])),
            wheel_rad=wheels[-1].tolist(),
            odometry_error_m=float(residual.max()),
            peak_rise_m=float(rise.max()),
            final_delta_m=(pos[-1] - pos[0]).tolist(),
        )

    if invalid:
        return result("inconsistent_wheel_motion")
    if abs(data["door_q"] - FIXTURES[kind][1]).max() > 0.005 or (data["handle_n"] > 0.1).any():
        return result("compartment_moved")
    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    other = 1 - i
    if (
        np.linalg.norm(data["position"][:, other] - data["position"][0, other], axis=1).max()
        > 0.005
        or (data["jaw_n"][:, other] > 0.1).any()
    ):
        return result("disturbed_" + s.items[other])
    held = (jaws > 0.2).all(axis=1) & (support < 0.1) & (data["item_support_n"][:, i] < 0.1)
    lift = _first(held & (rise > 0.05))
    if lift is None or not ((island if stow else support - island)[1:lift] > 0.1).any():
        return result("no_lift")
    events["lift"] = lift
    turned = _first(abs(abs(yaw) - np.pi) < 0.035, lift)
    if turned is None or abs(abs(yaw[-1]) - np.pi) > 0.035:
        return result("no_turn")
    events["turned"] = turned
    dist = np.linalg.norm(pos[:, :2] - s.goal_position[:2], axis=1)
    target_z = (
        s.goal_position[2] + pos[0, 2] - next(p.center[2] for p in s.places if p.name == s.item)
    )
    above = _first(held & (dist < 0.035) & (pos[:, 2] > target_z + 0.04), turned)
    if above is None or abs(axle[above, 1] - axle[lift, 1]) < 0.48:
        return result("missed_destination")
    events["above"] = above
    if not held[lift : above + 1].all():
        return result("lost_during_drive")
    upright = (data["rotation"][:, i] @ data["rotation"][0, i].T)[:, 2, 2] > 0.985
    settled = (
        ((support - island if stow else island) > 0.1)
        & (jaws == 0).all(axis=1)
        & (dist < 0.02)
        & (abs(pos[:, 2] - target_z) < 0.003)
        & upright
    )
    if not settled[-WINDOW:].all() or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001:
        return result("unstable_placement")
    events["settled"] = _first(settled, above)
    if not _clear(s, data):
        return result("room_overlap")
    return result()
