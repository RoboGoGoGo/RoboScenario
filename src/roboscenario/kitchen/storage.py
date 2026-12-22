"""Transfer groceries between a storage compartment and the island."""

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
# Keep v2 single-item plans unchanged. Each additional route has its own
# matched four-way choice of first object and first destination.
ROUTES = {
    "clear": "stow",
    "rearrange": "stow",
    "bus": "stow",
    "serve": "retrieve",
    "reset": "stow",
    "gather": "retrieve",
    "empty": "open",
    "organize": "retrieve",
}
PROFILES, ITEMS, GOALS, TASKS = {}, {}, {}, {}
for fixture in FIXTURES:
    for pair in PAIRS:
        for key in pair:
            name = counter.NAMES.get(key, key)
            for side in ("left", "right"):
                instructions = {
                    "stow": f"Take the {name} from the island and put it on the {side} inside the open {fixture}.",
                    "retrieve": f"Take the {name} out of the open {fixture} and put it on the {side} of the island.",
                }
                if fixture == "drawer":
                    instructions["open"] = (
                        f"Pull open the top drawer, take the {name} out and place it on the {side} of the island."
                    )
                other = next(k for k in pair if k != key)
                second = counter.NAMES.get(other, other)
                opposite = "right" if side == "left" else "left"
                instructions.update(
                    rearrange=f"Swap the {name} and {second} on the island. Store the {name} on the {side} in the open {fixture} first, then the {second} on the {opposite}. Bring the {second} back first.",
                    clear=f"Clear the island. Put the {name} on the {side} in the open {fixture}, then the {second} on the {opposite}.",
                    gather=f"From the open {fixture}, bring the {name} to the {side} of the island, then the {second} to the {opposite}.",
                    organize=f"Swap the {name} and {second} inside the open {fixture}. Stage the {name} on the {side} of the island first, then the {second} on the {opposite}. Return the {second} first.",
                )
                if fixture == "drawer":
                    instructions["empty"] = (
                        f"Open the top drawer. Bring the {name} to the {side} of the island, then the {second} to the {opposite}."
                    )
                if fixture == "fridge":
                    instructions.update(
                        bus=f"Clear the dining table. Put the {name} on the {side} of the open refrigerator, then the {second} on the {opposite}.",
                        serve=f"Bring the {name} from the open refrigerator to the {side} of the dining table, then the {second} to the {opposite}.",
                        reset=f"Swap the {name} and {second} on the dining table. Chill the {name} on the {side} of the open refrigerator first, then the {second} on the {opposite}. Return the {second} first.",
                    )
                for verb, instruction in instructions.items():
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


def dining(profile):
    return profile.split("_")[0] in ("bus", "serve", "reset")


def arrange(layout, kind, table=False):
    # Exchange equally wide modules so each opening faces the same island bay.
    name, opening, _, _ = FIXTURES[kind]
    bay, fixture = layout[name if table else "cabinet_2"], layout[name]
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
        if table:
            pantry = layout["pantry_drawers"]
            layout[pantry.name] = replace(
                pantry, center=tuple(np.array(pantry.center) - [0, 0.42, 0])
            )
            napkin = layout["napkin_dispenser"]
            layout[napkin.name] = replace(napkin, center=(-1.57, -0.27, 0.766))
        for prop in () if table else ("cortado_mug", "coffee_grinder", "espresso_beans"):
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


def two_shelves(profile, seed):
    """Vary the two-item shelf layout without changing historical single-item starts."""
    return bool(seed % 2 and profile in ("clear_fridge", "organize_fridge", "gather_fridge"))


def positions(profile, seed=0):
    """Return source and destination slots in the robot's left-to-right order."""
    verb, kind = profile.split("_")
    _, _, y, z = FIXTURES[kind]
    shelf = [(x, y, z) for x in (1.125 if kind == "cabinet" else 1.055, 1.235)]
    island = [(x, -0.485, 0.90) for x in (1.39, 1.005)]
    if two_shelves(profile, seed):
        shelf = [(shelf[0][0], y, z + 0.10), (shelf[1][0], y, 0.471)]
    if dining(profile):
        shelf = [(x, y, z) for x in (-2.105, -1.955)]
        island = [(x, 0.035, 0.766) for x in (-1.52, -1.89)]
    return (island, shelf) if ROUTES.get(verb, verb) == "stow" else (shelf, island)


def target(task, seed=0):
    return positions(PROFILES[task], seed)[1][int(GOALS[task][1] == "right")]


def pickup_order(profile, first, items):
    second = next(n for n in items if n != first)
    if profile.startswith(("organize_", "rearrange_", "reset_")):
        return first, second, second, first
    return first, second


def transfers(s, task=None):
    """Ordered (object, source, destination, stowing) legs in the same world."""
    verb, kind = s.storage.split("_")
    source, dest = positions(s.storage, s.seed)
    stow = ROUTES.get(verb, verb) == "stow"
    item, side = GOALS[task or s.task]
    first = s.items.index(item)
    slot = int(side == "right")
    objects = {p.name: p for p in s.places}

    def start(i):
        pt = np.array(objects[s.items[i]].center)
        if ROUTES.get(verb, verb) == "open":
            pt[1] -= FIXTURES[kind][1]
        return pt

    yield first, start(first), dest[slot], stow
    if verb in ROUTES:
        yield 1 - first, start(1 - first), dest[1 - slot], stow
    if verb in ("organize", "rearrange", "reset"):
        yield 1 - first, dest[1 - slot], source[first], not stow
        yield first, dest[slot], source[1 - first], not stow


def setup(s, layout, park, rig, dt):
    verb, kind = s.storage.split("_")
    verb = ROUTES.get(verb, verb)
    stow = verb == "stow"
    drawer = kind == "drawer"
    pull = verb == "open"
    table = dining(s.storage)
    surface = "dining_table" if table else ISLAND
    s.cold, opening = arrange(layout, kind, table)
    if two_shelves(s.storage, s.seed):
        # The middle shelf slides up 100 mm to leave room for the wrist
        # when reaching the lower shelf. Move its trim and supports with it.
        parts = tuple(
            replace(p, center=tuple(np.array(p.center) + [0, 0, 0.10]))
            if p.name.startswith("shelf_1")
            else p
            for p in s.cold.asset.parts
        )
        s.cold = layout[s.cold.name] = replace(s.cold, asset=replace(s.cold.asset, parts=parts))
    s.support = s.cold.name
    s.leaf = 2 if drawer else 0
    s.door = s.cold.asset.joints[s.leaf]
    s.pull = next(b for b in s.cold.asset.parts if b.name == s.door.name + "_pull")
    s.destination_bounds = layout[surface].bounds
    source, _ = positions(s.storage, s.seed)
    rng = np.random.default_rng(s.seed)
    for key, point in zip(s.items, source, strict=True):
        center = tuple(np.array(point) + np.r_[rng.uniform(-0.004, 0.004, 2), 0])
        if pull:
            center = (center[0], center[1] + opening, center[2])
        layout[key] = ra.Place(key, ra.load(key, fidelity="L1"), center, 0.0)
    s.goal_position = np.array(target(s.task, s.seed))
    x = -1.80 if table else 1.19
    pivot = 0.8 if table else 0.56
    axle = rig.interaction_points()["left_axle"][1]
    base = layout[park.name] = replace(
        park, center=(x, pivot + (axle if not stow else -axle), 0.0), yaw=0.0 if stow else np.pi
    )
    s.places = tuple(layout.values())
    s.arm = mount_tree(base, rig, parked=True)
    s.model = s.arm.physics
    s.jaws = [10, 11]
    width = 0.039
    carry = s.arm.coordinates("carry")[2:10]
    grasp = s.arm.coordinates("grasp")[2:10]
    wheels = np.zeros(2)
    s.start = np.r_[wheels, carry, 0.001, -0.001]
    s.moves = []

    def move(q, n, closed=False, travel=0.0, yaw=0.0, handle=False):
        wheels[:] += ra.robots.wheel_angles(base.asset, travel, yaw)
        gap = width if closed else 0.039
        if handle:
            gap = 0.009 if closed else 0.017
        pose = np.r_[wheels, q, gap - 0.038, 0.038 - gap]
        start = s.moves[-1][0] if s.moves else s.start
        duration = 1.875 * np.max(abs(pose[2:10] - start[2:10]) / s.model.speed[2:10])
        n = max(n, 25 * int(np.ceil(duration / (25 * dt * 0.95))))
        s.moves.append((pose, n, closed))

    if pull:
        # Pitch the jaw axis across the horizontal bar, then back the chassis
        # away. Only the finger contacts exert force on the prismatic joint.
        theta, reach = 0.65, 0.62
        bar = (s.cold.root @ np.r_[s.door.handle, 1])[:3]
        direction = aim(x - bar[0], reach, bar[2], a=theta)
        direction[1] = [0, -np.sin(theta), np.cos(theta)]
        hook = solve(s, direction, grasp)
        ready = hook.copy()
        ready[0] += 0.008
        approach = bar[1] - reach - base.center[1]
        move(ready, 500, handle=True)
        move(ready, 450, travel=approach - 0.09, handle=True)
        move(hook, 600, travel=0.09, handle=True)
        move(hook, 125, True, handle=True)
        move(hook, 850, True, travel=-opening, handle=True)
        move(hook, 100, handle=True)
        move(ready, 600, travel=-0.085, handle=True)
        move(carry, 525)
        move(carry, 425, travel=opening + 0.085 - approach)

    facing_storage = not stow
    for idx, pickup_point, destination, stow in transfers(s):
        if facing_storage == stow:
            move(carry, 1050, yaw=(-1 if facing_storage else 1) * np.pi)
        obj = layout[s.items[idx]]
        sites = counter.sites(obj)
        height = sites["left_side"][2] - obj.center[2]
        width = np.linalg.norm(sites["left_side"] - sites["right_side"]) / 2
        for pickup, point, inside in [(True, pickup_point, not stow), (False, destination, stow)]:
            sign = 1 if inside else -1
            reach = (0.789 if kind == "cabinet" else 0.635) if inside else 0.53
            if inside and kind == "fridge" and point[2] < 0.50:
                reach = 0.79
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
        facing_storage = stow
    s.steps = sum(n for _, n, _ in s.moves)
    s.drive = Drive(
        s, [s.cold, layout[surface], *(layout[k] for k in s.items)], dt, pad_midpoints=pull
    )
    s.drive.destination = surface
    s.world = s.drive.world
    s.contact_parts = tuple(name for name, _ in s.arm._pads())
    s.initial = s.world.state_dict()
    s.initial["state"][s.world.key(s.support + "." + s.door.name, "q")] = 0.0 if pull else opening
    s.world.restore(s.initial)


def score(s, data):
    """Require the selected grocery to travel in the jaws and rest on the requested surface."""
    if s.storage.split("_")[0] in ROUTES:
        return _score_route(s, data)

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
    travel_q = data["door_q"]
    pull = verb == "open"
    if pull:
        grip = (data["handle_n"] > 0.2).all(axis=1)
        handle = _first(grip)
        if handle is None or abs(travel_q[0]) > 0.001 or abs(travel_q[:handle]).max() > 0.015:
            return result("no_handle_grasp")
        events["handle"] = handle
        opened = _first(travel_q > 0.37, handle)
        if (
            opened is None
            or abs(travel_q[opened:] - 0.385).max() > 0.016
            or (jaws[:opened] > 0.1).any()
        ):
            return result("no_opening")
        pulling = (travel_q > 0.05) & (travel_q < 0.32)
        if pulling.sum() < WINDOW or not grip[pulling].all():
            return result("lost_handle")
        events["drawer_open"] = opened
    elif abs(travel_q - FIXTURES[kind][1]).max() > 0.005 or (data["handle_n"] > 0.1).any():
        return result("compartment_moved")
    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    other = 1 - i
    shift = data["position"][:, other] - data["position"][0, other]
    if pull:
        shift[:, 1] += travel_q
    if np.linalg.norm(shift, axis=1).max() > 0.005 or (data["jaw_n"][:, other] > 0.1).any():
        return result("disturbed_" + s.items[other])
    held = (jaws > 0.2).all(axis=1) & (support < 0.1) & (data["item_support_n"][:, i] < 0.1)
    lift = _first(held & (rise > 0.05), events.get("drawer_open", 0))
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


def _score_route(s, data):
    """Check each handoff in order, including temporary placements during swaps."""
    from .drive import odometry
    from .outcomes import WINDOW, _clear, _first

    axle, yaw, wheels, travel, residual, invalid = odometry(s, data)
    verb, kind = s.storage.split("_")
    events = {}
    legs = list(transfers(s))

    def result(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            storage=s.storage,
            activity=s.storage,
            destination=s.support if legs[-1][3] else s.drive.destination,
            travel_m=float(abs(np.diff(travel)).sum()),
            wheel_rad=wheels[-1].tolist(),
            odometry_error_m=float(residual.max()),
        )

    if invalid:
        return result("inconsistent_wheel_motion")
    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    angle = data["door_q"]
    q = FIXTURES[kind][1]
    after = 0
    if verb == "empty":
        pull = (data["handle_n"] > 0.2).all(axis=1)
        touch = _first(pull)
        if touch is None or abs(angle[0]) > 0.001 or abs(angle[:touch]).max() > 0.015:
            return result("no_handle_grasp")
        events["handle"] = touch
        after = _first(angle > 0.37, touch)
        pulling = (angle > 0.05) & (angle < 0.32)
        if (
            after is None
            or pulling.sum() < WINDOW
            or not pull[pulling].all()
            or abs(angle[after:] - q).max() > 0.016
            or (data["jaw_n"][:after] > 0.1).any()
        ):
            return result("no_opening")
        events["drawer_open"] = after
    elif abs(angle - q).max() > 0.005 or (data["handle_n"] > 0.1).any():
        return result("compartment_moved")

    heights = [
        data["position"][0, i, 2] - next(p.center[2] for p in s.places if p.name == name)
        for i, name in enumerate(s.items)
    ]
    min_travel = 0.20 if dining(s.storage) else 0.48
    for j, (i, start, dest, stow) in enumerate(legs):
        label = f"trip_{j + 1}_"
        pos = data["position"][:, i]
        jaw = data["jaw_n"][:, i]
        island = data["table_support_n" if dining(s.storage) else "island_support_n"][:, i]
        shelf = data["support_n"][:, i] - island
        held = (
            (jaw > 0.2).all(axis=1)
            & (data["support_n"][:, i] < 0.1)
            & (data["item_support_n"][:, i] < 0.1)
        )
        lift = _first(held & (pos[:, 2] > start[2] + heights[i] + 0.05), after)
        initial_yaw = 0 if stow == legs[0][3] else np.pi
        if (
            lift is None
            or abs(abs(yaw[lift]) - initial_yaw) > 0.035
            or not (
                ((island if stow else shelf) > 0.1)
                & (np.linalg.norm(pos[:, :2] - start[:2], axis=1) < 0.02)
            )[after:lift].any()
            or (data["jaw_n"][after:lift, 1 - i] > 0.1).any()
        ):
            return result(label + "no_lift")
        events[label + "lift"] = lift
        turned = _first(abs(abs(yaw) - (np.pi - initial_yaw)) < 0.035, lift)
        if turned is None:
            return result(label + "no_turn")
        events[label + "turned"] = turned
        distance = np.linalg.norm(pos[:, :2] - dest[:2], axis=1)
        dz = pos[:, 2] - dest[2] - heights[i]
        above = _first(held & (distance < 0.035) & (dz > 0.04), turned)
        if (
            above is None
            or abs(axle[above, 1] - axle[lift, 1]) < min_travel
            or not held[lift : above + 1].all()
        ):
            return result(label + "missed_destination")
        events[label + "above"] = above
        stable = (
            ((shelf if stow else island) > 0.1)
            & (jaw == 0).all(axis=1)
            & (distance < 0.02)
            & (abs(dz) < 0.003)
            & ((data["rotation"][:, i] @ data["rotation"][0, i].T)[:, 2, 2] > 0.985)
        )
        settled = _first(stable, above)
        if settled is None or (data["jaw_n"][lift:settled, 1 - i] > 0.1).any():
            return result(label + "unstable_placement")
        if not any(k == i for k, *_ in legs[j + 1 :]) and (
            not stable[-WINDOW:].all()
            or np.ptp(pos[-WINDOW:], axis=0).max() > 0.001
            or (distance[settled:] > 0.02).any()
            or (jaw[settled:] > 0.1).any()
        ):
            return result(label + "lost_placement")
        events[label + "settled"] = after = settled
    if not _clear(s, data, moving=s.items):
        return result("room_overlap")
    return result()
