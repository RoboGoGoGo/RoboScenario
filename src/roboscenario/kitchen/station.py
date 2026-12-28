"""Set up counter manipulation and mobile deliveries in the Home kitchen."""

from dataclasses import replace
from itertools import combinations

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from .. import HOME
from ..asset_arm import mount_tree
from ..asset_inputs import load_layout
from ..sensor_rig import start_group
from ..tasks import CUP_TARGETS, FOOD_TARGETS, LIFT, PLACE
from . import DT as DT
from . import counter, drive, fridge, pantry, shuttle, storage

ROOMS = (HOME,)
# Station also reconstructs v2 recordings from previous kitchen layouts.
REPLAY_ROOMS = (*ROOMS, "galley_kitchen", "corner_kitchen")
SINGLE_TASKS = {
    "lift": "Lift the cortado mug and keep it raised.",
    "place": "Move the cortado mug across the counter and set it down in front of the coffee grinder.",
    "hold": "Keep the arm still and leave the mug on the counter.",
}
ITEM, CUP = (t.asset for t in CUP_TARGETS)
CUPS = (ITEM, CUP)
# Keep the small cup at the beans unseen during development.
CHOICES = {
    **{LIFT.command(t): (t.asset, LIFT.destination) for t in CUP_TARGETS},
    "mug_grinder": (ITEM, "coffee_grinder"),
    "cup_grinder": (CUP, "coffee_grinder"),
    "mug_beans": (ITEM, "espresso_beans"),
}
OBJECTS = {t.asset: t.label.lower() for t in CUP_TARGETS}
LANDMARKS = {"coffee_grinder": "coffee grinder", "espresso_beans": "coffee beans"}
TASKS = {
    **SINGLE_TASKS,
    **{
        key: (
            f"Lift the {OBJECTS[item]} and keep it raised."
            if landmark is None
            else f"Set the {OBJECTS[item]} down in front of the {LANDMARKS[landmark]}."
        )
        for key, (item, landmark) in CHOICES.items()
    },
    "cups_hold": "Keep the arm still and leave both cups on the counter.",
}


# Stable short identifiers for the workspace, plan and recorded instructions.
INGREDIENTS = counter.INGREDIENTS
FOOD_SETS = counter.FOOD_SETS
FOOD_GOALS = {
    task.command(t): (t.asset, task.destination) for t in FOOD_TARGETS for task in (LIFT, PLACE)
}
# Board sides are from the parked robot's perspective (it faces local -Y).
BOARD = "cutting_board"
BOARD_X = {"left": 0.075, "right": -0.075}
BOARD_SETS = tuple(combinations(INGREDIENTS, 2))
BOARD_MOVES = {}
for key, asset in INGREDIENTS.items():
    for side in BOARD_X:
        goal = f"{key}_board_{side}"
        BOARD_MOVES[goal] = ((asset, side),)
        TASKS[goal] = f"Put the {key} on the {side} side of the cutting board."
for left, right in BOARD_SETS:
    # The same final arrangement can be produced in either order.
    for first, second in ((left, right), (right, left)):
        goal = f"{first}_then_{second}"
        sides = {left: "left", right: "right"}
        BOARD_MOVES[goal] = tuple((INGREDIENTS[k], sides[k]) for k in (first, second))
        TASKS[goal] = (
            f"On the cutting board, put the {first} on the {sides[first]}, "
            f"then the {second} on the {sides[second]}."
        )
BOARD_GOALS = {key: (moves[0][0], BOARD) for key, moves in BOARD_MOVES.items()}
TASKS.update(counter.TASKS)
TASKS.update(drive.TASKS)
TASKS.update(fridge.TASKS)
TASKS.update(shuttle.TASKS)
TASKS.update(pantry.TASKS)
TASKS.update(storage.TASKS)
TARGETS = {
    **CHOICES,
    **FOOD_GOALS,
    **BOARD_GOALS,
    **counter.GOALS,
    **drive.GOALS,
    **fridge.GOALS,
    **shuttle.GOALS,
    **pantry.GOALS,
    **storage.GOALS,
}
for target in FOOD_TARGETS:
    TASKS[LIFT.command(target)] = f"Pick up the {target.key} and keep it raised."
    TASKS[PLACE.command(target)] = f"Put the {target.key} in the bowl."


def food_goals(ingredients, *, board=False, bare=False, mobile=False):
    available = counter.OBJECTS if bare else INGREDIENTS
    if (
        not isinstance(ingredients, (list, tuple))
        or not 1 <= len(ingredients) <= 2
        or any(not isinstance(k, str) or k not in available for k in ingredients)
        or len(set(ingredients)) != len(ingredients)
    ):
        raise ValueError("Choose one or two distinct kitchen ingredients")
    if mobile:
        return drive.goals(ingredients)
    if bare:
        return counter.goals(ingredients)
    if board:
        assets = {INGREDIENTS[k] for k in ingredients}
        return tuple(
            key for key, moves in BOARD_MOVES.items() if all(a in assets for a, _ in moves)
        )
    return tuple(
        goal
        for k in ingredients
        for goal, (asset, _) in FOOD_GOALS.items()
        if asset == INGREDIENTS[k]
    )


def default_ingredients(task):
    if task in storage.ITEMS:
        return storage.ITEMS[task]
    if task in pantry.ITEMS:
        return pantry.ITEMS[task]
    if task in shuttle.ITEMS:
        return shuttle.ITEMS[task]
    if task in drive.GOALS:
        return next(pair for pair in FOOD_SETS if task in drive.goals(pair))
    if task in counter.GOALS:
        return counter.default_items(task)
    if task in BOARD_GOALS:
        pairs = BOARD_SETS if len(BOARD_MOVES[task]) == 2 else FOOD_SETS
        return next(pair for pair in pairs if task in food_goals(pair, board=True))
    if task not in FOOD_GOALS:
        return None
    return next(pair for pair in FOOD_SETS if task in food_goals(pair))


def _adjust(rig, pose, offset):
    """Solve a small lateral change in the wrist position at fixed orientation."""
    q = dict(pose)
    axes = [j.name for j in rig.joints if j.kind == "revolute" and j.parent != "base"]

    def wrist(values):
        return rig.site_frames(values)["wrist"][:3].ravel()

    target = wrist(q).copy()
    target[3] += offset
    for _ in range(6):
        current = wrist(q)
        if np.linalg.norm(target - current) < 1e-8:
            return q
        jac = np.stack(
            [(wrist({**q, k: q.get(k, 0) + 1e-6}) - current) / 1e-6 for k in axes], axis=1
        )
        delta = np.linalg.lstsq(jac, target - current, rcond=1e-5)[0]
        for k, d in zip(axes, delta, strict=True):
            q[k] = float(q.get(k, 0) + d)
    raise ValueError("Object outside wrist adjustment range")


class Station:
    """Couple the robot, work surfaces and selected objects in the contact solver."""

    def __init__(
        self,
        seed,
        task,
        room="home_kitchen",
        *,
        ingredients=None,
        legacy_fridge=False,
        refrigerator=None,
        stocked=True,
    ):
        if (
            type(seed) is not int
            or not 0 <= seed < 2**32
            or room not in REPLAY_ROOMS
            or task not in TASKS
        ):
            raise ValueError("Expected a uint32 seed, catalog kitchen and supported task")
        self.seed, self.task, self.room = seed, task, room
        self.instruction = TASKS[task]
        self.paired = task not in SINGLE_TASKS
        self.items = CUPS if self.paired else (ITEM,)
        self.board_moves = BOARD_MOVES.get(task, ())
        self.fridge = task in fridge.GOALS
        self.shuttle = task in shuttle.GOALS
        self.storage = storage.PROFILES.get(task)
        self.mobile = bool(self.storage) or task in drive.GOALS or self.fridge or self.shuttle
        self.pantry = task in pantry.GOALS
        self.bare = task in counter.GOALS or self.pantry
        self.surface = None if self.bare or self.mobile else BOARD if self.board_moves else "bowl"
        if ingredients is None:
            ingredients = default_ingredients(task)
        if ingredients is not None:
            if self.storage:
                goals = storage.goals(self.storage, ingredients)
            elif self.pantry:
                goals = pantry.goals(ingredients)
            elif self.shuttle:
                goals = shuttle.goals(ingredients)
            else:
                goals = food_goals(
                    ingredients, board=bool(self.board_moves), bare=self.bare, mobile=self.mobile
                )
            if room != "home_kitchen" or task not in goals:
                raise ValueError("Food task requires its ingredient in Home kitchen")
            self.items = tuple(counter.OBJECTS[k] for k in ingredients)
            if self.surface:
                self.items += (self.surface,)
        self.ingredients = tuple(ingredients) if ingredients else None
        self.item, self.landmark = TARGETS.get(task, (ITEM, None))
        self.skill = (
            ("place" if self.landmark else "lift")
            if task in TARGETS
            else ("hold" if task == "cups_hold" else task)
        )
        if self.bare:
            self.skill = task.split("_")[0]
        (model,) = ra.environment_info(room)["robots"]
        layout = {p.name: p for p in load_layout(room)}
        self.layout_hash = start_group(layout.values())
        (park,) = [p for p in layout.values() if p.asset.name == model]
        rig = ra.robots.load_robot(model)
        if park.asset != ra.load(model, fidelity="L1"):
            raise ValueError("Unexpected robot geometry")
        rig = replace(rig, asset=park.asset)
        if self.storage:
            storage.setup(self, layout, park, rig, DT)
            return
        if self.fridge:
            if room != "home_kitchen":
                raise ValueError("Refrigerator retrieval requires Home kitchen")
            fridge.setup(
                self,
                layout,
                park,
                rig,
                DT,
                fridge.COLD if legacy_fridge else refrigerator,
                stocked and not legacy_fridge,
            )
            return
        # Align the initial axle to the authored pick sites before recording.
        mug = layout[ITEM]
        sites = mug.interaction_points()
        grip = rig.interaction_points(rig.poses["grasp"])
        shift = sites["left_side"] - (park.root @ np.r_[grip["left_contact"], 1])[:3]
        self.approach = float(-shift @ park.root[:3, 1])
        base = ra.robots.drive(park, *ra.robots.wheel_angles(park.asset, self.approach))
        layout[base.name] = base
        self.arm = mount_tree(base, rig, parked=True)
        self.model = self.arm.physics
        rng = np.random.default_rng(seed)
        if self.ingredients:
            # Bring the existing island bowl or cutting board to the pickup area.
            # The board needs more room for the open fingers on each side.
            del layout[ITEM]
            limits = (0.218, 0.232) if self.board_moves else (0.17, 0.215)
            for i, name in enumerate(self.items):
                if self.pantry and i == 1:
                    lower = layout[self.items[0]]
                    point = (*lower.center[:2], lower.bounds[1, 2])
                else:
                    if self.pantry:
                        x = rng.uniform(-0.009, 0.009)
                    elif name == self.surface:
                        x = 0
                    else:
                        x = (1 if (i + seed) % 2 else -1) * rng.uniform(*limits)
                    point = mug.center + base.root[:3, 0] * (x + 0.16)
                    if self.shuttle and i == 1:
                        point = drive.target("bowl")
                layout[name] = ra.Place(
                    name, ra.load(name, fidelity="L0" if name == BOARD else "L1"), point, mug.yaw
                )
            mug = layout[self.items[0] if self.shuttle or self.pantry else self.item]
        elif self.paired:
            # Geometry and body ordering never depend on the requested object.
            layout[CUP] = ra.Place(CUP, ra.load(CUP, fidelity="L1"), mug.center, mug.yaw)
            for i, name in enumerate(CUPS):
                x = (1 if (i + seed) % 2 else -1) * rng.uniform(0.177, 0.202)
                point = mug.center + base.root[:3, 0] * (x + 0.16)
                layout[name] = replace(layout[name], center=tuple(point))
            mug = layout[self.item]
        else:
            dx = float(rng.uniform(-0.025, 0.025))
            mug = replace(mug, center=tuple(mug.center + base.root[:3, 0] * dx))
            layout[ITEM] = mug
        self.places = tuple(layout.values())
        (support,) = [
            p
            for p in self.places
            if p.asset.name == "cabinet"
            and np.all(p.bounds[0, :2] <= mug.bounds[0, :2])
            and np.all(p.bounds[1, :2] >= mug.bounds[1, :2])
            and abs(p.bounds[1, 2] - mug.bounds[0, 2]) < 1e-8
        ]
        self.support = support.name
        if self.paired:
            x = float((mug.root[:3, 3] - base.root[:3, 3]) @ base.root[:3, 0])
            pose, raised = self._poses(mug, x)
        else:
            pose = _adjust(rig, rig.poses["grasp"], dx)
            raised = _adjust(rig, rig.poses["lift"], dx)
        for side in ("left", "right"):
            if not np.allclose(
                self.arm.points(pose)[side + "_contact"],
                counter.sites(mug)[side + "_side"],
                atol=1e-7,
            ):
                raise ValueError("Finger sites do not match the placed object")
        # The front strip is clear between the two pickup positions.
        destination = support.root @ [-0.16, -0.205, 0.90, 1.0]
        if self.pantry:
            destination = support.root @ [-pantry.SIDES[self.landmark], -0.205, 0.90, 1.0]
        elif self.shuttle:
            destination = np.r_[shuttle.destinations(self.landmark, mug.center)[0], 1.0]
        elif self.mobile:
            destination = np.r_[drive.target(self.landmark), 1.0]
        elif self.board_moves:
            destination = (
                layout[BOARD].root[:, 3] + BOARD_X[self.board_moves[0][1]] * base.root[:, 0]
            )
        elif self.landmark == "bowl":
            destination = layout["bowl"].root[:, 3]
            release, above = self._poses(mug, 0.0)
            release["torso"] += 0.048
        elif self.landmark:
            landmark = layout[self.landmark]
            local = np.linalg.inv(support.root) @ landmark.root[:, 3]
            destination = support.root @ [np.clip(local[0], -0.075, 0.075), -0.205, 0.90, 1.0]
            x_goal = float((destination[:3] - base.root[:3, 3]) @ base.root[:3, 0])
            release, above = self._poses(mug, x_goal)
        self.goal = destination[:3] - layout[self.item].root[:3, 3]
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]
        self.start = self.arm.coordinates("carry" if self.paired else "lift")
        self.start[self.jaws] = 0
        self.start[self.model.joint_names.index("torso")] += rng.uniform(-0.015, 0.015)
        if self.mobile:
            self.destination_bounds = layout[drive.ISLAND].bounds
            self.drive = drive.Drive(
                self, [support, layout[drive.ISLAND], *(layout[k] for k in self.items)], DT
            )
            self.world = self.drive.world
            self.contact_parts = tuple(name for name, _ in self.arm._pads())
        else:
            session = self.arm.connect(
                [base, support, *(layout[name] for name in self.items)],
                pose=dict(zip(self.model.joint_names, self.start, strict=True)),
                dt=DT,
            )
            self.world = session.world
            self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()
        self.moves = []

        def move(q, n, closed):
            target = self.arm.coordinates(q)
            if not closed:
                target[self.jaws] = 0
            self.moves.append((target, n, closed))

        if self.pantry:
            pantry.trajectory(self, layout, move)
        elif self.shuttle:
            shuttle.trajectory(self, layout, move)
        elif self.mobile:
            self.drive.trajectory(self, layout, pose, raised, move)
        elif self.bare:
            counter.trajectory(self, layout, move)
        elif self.board_moves:
            self._board_trajectory(layout, move)
        else:
            if self.paired:
                move(raised, 175, False)
            move(pose, 200, False)
            move(pose, 75, True)
            move(raised, 200, True)
            move(raised, 50, True)
            if self.skill == "place":
                move("carry", 175, True)
                move(above if self.paired else "lower", 175, True)
                move(release if self.paired else "serve", 200, True)
                move(release if self.paired else "serve", 75, False)
                move(above if self.paired else "lower", 200, False)
                move(above if self.paired else "lower", 50, False)
            elif self.paired and self.skill == "lift":
                move(raised, 875, True)
        self.steps = sum(n for _, n, _ in self.moves)

    def _board_trajectory(self, layout, move):
        base = self.arm.base.root
        top = layout[BOARD].bounds[1, 2] - layout[self.support].bounds[1, 2]
        for i, (name, side) in enumerate(self.board_moves):
            obj = layout[name]
            x = (obj.root[:3, 3] - base[:3, 3]) @ base[:3, 0]
            grasp, raised = self._poses(obj, x)
            release, above = self._poses(obj, BOARD_X[side])
            release["torso"] += top + 0.004
            if i:
                move("carry", 150, False)
            move(raised, 175, False)
            move(grasp, 200, False)
            move(grasp, 75, True)
            move(raised, 200, True)
            move(raised, 50, True)
            move("carry", 175, True)
            move(above, 175, True)
            move(release, 200, True)
            move(release, 75, False)
            move(above, 200, False)
            move(above, 50, False)

    def _poses(self, item, x):
        """Fit catalog wrist templates to the selected object's opposing sites."""
        rig = self.arm.rig
        near, high, origin = ("grasp", "lift", -0.16) if x < 0 else ("serve", "lower", 0.16)
        low = _adjust(rig, rig.poses[near], x - origin)
        sites = counter.sites(item)
        half = np.linalg.norm(sites["left_side"] - sites["right_side"]) / 2
        low["torso"] += sites["left_side"][2] - self.arm.points(low)["left_contact"][2]
        low["finger_joint1"] = half - 0.038
        low["finger_joint2"] = -low["finger_joint1"]
        return low, _adjust(rig, rig.poses[high], x - origin)

    def teacher(self, grip_n, stationary=False):
        start = self.start
        for end, n, grasp in (
            [(start, self.steps, False)] if stationary or self.skill == "hold" else self.moves
        ):
            for i in range(1, n + 1):
                u = i / n
                ref = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                rate = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                state = self.world.observe()
                q, v = state["arm.q"], state["arm.v"]
                if self.mobile:
                    effort = self.drive.control(state, ref, rate)
                else:
                    mass, bias, *_ = dynamics(self.model.arm, q, v)
                    effort = bias + mass @ (85**2 * (ref - q) + 170 * (rate - v))
                if grasp:
                    force = min(grip_n * grasp, 20.0) if self.fridge else grip_n
                    effort[self.jaws] = [-force, force]
                yield np.clip(effort, -self.model.effort, self.model.effort)
            start = end
