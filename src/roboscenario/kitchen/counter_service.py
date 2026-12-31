"""Selection, stacking and ordered transfers on a furnished worktop."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from roboassets.solids import body_frame

from . import DT
from .activities import ACTIVITIES
from .finishes import BLUE, STEEL, WHITE
from .jobs import JOBS
from .loading import scaled
from .outcomes import _clear, _first
from .service_area import service_area
from .tabletop import prop
from .transfers import TransferPlan


def _plate(color=BLUE):
    # Small thick-walled dipping plate, sized for the 76 mm gripper opening.
    return prop(
        "dipping_plate",
        (0.068, 0.068, 0.032),
        0.065,
        [
            ra.Part("foot", (0, 0, 0.002), (0.0315, 0.004), WHITE),
            ra.Part(
                "dish",
                (0, 0, 0.0175),
                (0.034, 0.029),
                color,
                collision=False,
                profile=(
                    (0, -0.0145),
                    (0.023, -0.0145),
                    (0.031, -0.01),
                    (0.034, 0.010),
                    (0.033, 0.0145),
                    (0.031, 0.0145),
                    (0.027, -0.005),
                    (0, -0.005),
                ),
            ),
        ],
    )


def _spoon():
    # Thick-handled ceramic soup spoon. The pinch is on the raised stem.
    return prop(
        "soup_spoon",
        (0.026, 0.159, 0.032),
        0.062,
        [
            ra.Part("grip", (0, 0.021, 0.016), (0.026, 0.116, 0.032), BLUE, bevel=0.011),
            ra.Part("neck", (0, -0.032, 0.012), (0.016, 0.042, 0.016), WHITE, bevel=0.006),
            ra.Part(
                "scoop",
                (0, -0.056, 0.011),
                (0.023, 0.022),
                WHITE,
                collision=False,
                profile=(
                    (0, -0.011),
                    (0.012, -0.010),
                    (0.02, -0.004),
                    (0.023, 0.010),
                    (0.021, 0.011),
                    (0.017, 0),
                    (0.01, -0.006),
                    (0, -0.007),
                ),
            ),
        ],
    )


def _saucer(color):
    """Shallow sorting dish with a flat well and rolled rim."""
    return ra.Asset(
        "saucer",
        (
            ra.Part("base", (0, 0, 0.003), (0.051, 0.006), color, visible=False),
            ra.Part(
                "glaze",
                (0, 0, 0.006),
                (0.061, 0.012),
                color,
                collision=False,
                profile=(
                    (0, -0.006),
                    (0.057, -0.006),
                    (0.061, 0.004),
                    (0.060, 0.006),
                    (0.057, 0.006),
                    (0.051, 0),
                    (0, 0),
                ),
            ),
        ),
    )


def _spoon_rest(variant):
    return ra.Asset(
        "spoon_rest",
        (
            ra.Part(
                "base", (0, 0, 0.004), (0.088 + 0.004 * variant, 0.194, 0.008), WHITE, bevel=0.003
            ),
            *(
                ra.Part(
                    f"rail_{i + 1}",
                    (0, i * 0.092, 0.009),
                    (0.080 + variant * 0.004, 0.005, 0.009),
                    BLUE,
                    bevel=0.002,
                )
                for i in (-1, 1)
            ),
        ),
    )


def _coaster():
    return ra.Asset(
        "cork_coaster",
        (
            ra.Part("cork", (0, 0, 0.003), (0.053, 0.006), ra.Finish((171, 112, 65))),
            ra.Part(
                "inlay", (0, 0, 0.003), (0.0532, 0.002), ra.Finish((100, 60, 33)), collision=False
            ),
        ),
    )


def _basket():
    # Slatted base and wire rails leave the fruit visible to the wrist.
    parts = [ra.Part("base", (0, 0, 0.002), (0.136, 0.234, 0.004), STEEL, visible=False)]
    for i in range(13):
        parts.append(
            ra.Part(
                "slat_" + str(i),
                (0, (i - 6) * 0.018, 0.002),
                (0.136, 0.004, 0.004),
                STEEL,
                collision=False,
                round_axis="x",
            )
        )
    for j in (-1, 1):
        for level in (0, 1, 2):
            z = 0.002 + 0.014 * level
            parts.append(
                ra.Part(
                    f"rail_{j + 1}_{level}",
                    (j * 0.066, 0, z),
                    (0.004, 0.234, 0.004),
                    STEEL,
                    round_axis="y",
                )
            )
            parts.append(
                ra.Part(
                    f"end_{j + 1}_{level}",
                    (0, j * 0.115, z),
                    (0.136, 0.004, 0.004),
                    STEEL,
                    round_axis="x",
                )
            )
        for i in (-1, 1):
            parts.append(
                ra.Part(
                    f"post_{j + 1}_{i + 1}",
                    (j * 0.066, i * 0.115, 0.016),
                    (0.004, 0.004, 0.032),
                    STEEL,
                    round_axis="z",
                )
            )
    return ra.Asset("produce_basket", parts)


def _tableware(asset, variant, scale):
    """Vary the physical size and profile while preserving the grasp axis."""
    shape = scaled(asset, scale)
    tint = (BLUE, ra.Finish((59, 134, 113)), ra.Finish((55, 75, 155)))[variant]
    parts = []
    for part in shape.parts:
        if part.name in {"dish", "glaze", "grip"}:
            part = replace(part, finish=tint)
        if part.profile:
            # Narrow the foot on flared designs while retaining the rim diameter.
            foot = (1.0, 0.92, 0.86)[variant]
            part = replace(
                part,
                profile=tuple((radius * (foot if z < 0 else 1), z) for radius, z in part.profile),
            )
        parts.append(part)
    return replace(shape, parts=tuple(parts))


def _fixed(asset):
    return replace(asset, parts=tuple(replace(p, link="fixed", mass=0.0) for p in asset.parts))


def _settled_layer(data, layers, i, root, secure, speed, loss):
    """A topping can briefly jostle the support under it, but cannot move it away.

    Require a half second of quiet support before the next operation and
    again at the end. Permit an impact only after a carried upper layer
    actually contacts the stack. Check drift even during that impact.
    """
    still = secure & (speed < 0.01)
    place = _first(still, after=loss, window=125)
    if place is None or place > loss + 525 or not still[-125:].all():
        return None
    if np.linalg.norm(root[place:] - root[place], axis=1).max() > 0.005:
        return None
    if not secure[place:].all() or speed[place:].max() > 0.10:
        return None
    allowed = still.copy()
    parent = i
    for child, base in sorted(layers.items()):
        if base != parent:
            continue
        parent = child
        loaded = data["support_n"][:, child] > 0.1
        lifted = _first(~loaded & (data["jaw_n"][:, child] > 0.2).all(axis=1), after=place)
        if lifted is None:
            return None
        impacts = np.flatnonzero(loaded[lifted:])
        if not len(impacts):
            return None
        tick = lifted + int(impacts[0])
        allowed[tick : tick + 225] = True
    return place if allowed[place:].all() else None


class CounterService(TransferPlan):
    """Carry each body with the same locked base and no intervening reset."""

    grip_n = 5.0
    torso = 0.17
    height = 0.128
    floor = 0.0

    def __init__(self, seed, room, target, design, action, *, recorded_revision=None):
        self.recorded_revision = recorded_revision
        self.seed, self.room, self.design, self.action = seed, room, design, action
        self.item, self.destination = target.asset, target.destination
        activity = ACTIVITIES.get(action)
        places, counter, mid = service_area(activity, design, seed, self.item)
        base = places["mobile_panda"]
        if activity and activity.site == "table":
            self.torso = 0.17 + mid[2] - 0.9144
        self.support = counter.name
        loads = []
        fixed = []

        def point(x, y, z=0):
            return mid + base.root[:3, :3] @ [x, y, z]

        ingredients = design.get("ingredients", {})

        def carry(name, asset, source, goal, grip):
            if not activity and name in ingredients:
                from .ingredients import pinch_force

                grip = ingredients[name]["grip_height_mm"] / 1000
                self.grip_n = max(pinch_force(ingredients[name]), self.grip_n if loads else 0.0)
                if action == "sort_produce" and ingredients[name]["key"] == "orchard_lime":
                    # The long lime balances just above its maximum diameter.
                    grip += 0.0006
            places.pop(name, None)
            loads.append(
                (ra.Place(name, asset, tuple(point(*source)), base.yaw), point(*goal), grip)
            )

        def load(name, scale=1, *, slot=None):
            if (slot or name) in ingredients:
                from .ingredients import load as whole

                return whole(design, name, slot=slot)
            a = ra.load(name, fidelity="L1")
            return scaled(a, scale) if scale != 1 else a

        def rest(name, asset, pos):
            p = ra.Place(name, asset, tuple(point(*pos)), base.yaw)
            places[name] = p
            fixed.append(p)
            return p

        sign = 1 if seed % 2 else -1
        variant = seed % 3
        x = sign * (0.105, 0.165, 0.218)[variant]
        y = (0.048, -0.032, 0.004)[variant]
        dest = -sign * (0.16, 0.11, 0.175)[variant]
        self.receiver = self.pad = counter
        self.distractors = []
        self.processes = {}
        self.hold = action in ("select_apple", "select_tomato")
        if activity:
            from .service import arrange_service

            self.instruction = activity.label + "."
            self.pickup_support = counter.name
            arrange_service(self, activity, places, base, point, rest, carry, fixed, variant, sign)
        elif action in JOBS:
            from .prep import arrange

            job = JOBS[action]
            self.hold = job.goal == "hold"
            self.instruction = job.label + "."
            self.pickup_support = counter.name if job.source == "counter" else job.source
            arrange(self, job, places, base, point, rest, carry, fixed, variant, sign)
        elif action == "unstack_plates":
            self.instruction = "Lift the top plate off the white plate and set it on the clear counter beside the stack."
            self.pickup_support = "white_plate"
            rest(self.pickup_support, _fixed(_plate(WHITE)), (x, y))
            size = (0.90, 0.95, 1.0)[variant]
            carry(
                self.item,
                _tableware(_plate(), variant, size),
                (x, y, 0.032),
                (dest, -y),
                0.016 * size,
            )
        elif action == "separate_bowls":
            self.instruction = (
                "Lift the ramekin out of the large bowl and put it upright on the counter."
            )
            size = (0.65, 0.68, 0.70)[variant]
            self.pickup_support = "large_bowl"
            bowl = ra.Place(self.pickup_support, load("bowl", 0.88), tuple(point(x, y)), base.yaw)
            places[bowl.name] = self.receiver = bowl
            self.pad = _well(bowl)
            fixed.append(self.pad)
            carry(
                self.item,
                _tableware(load("ramekin"), variant, size),
                (x, y, self.pad.asset.parts[0].size[-1]),
                (dest, -y),
                0.034 * size,
            )
        elif action == "rest_spoon":
            self.instruction = "Put the soup spoon lengthwise on its rest. Leave the cup in place."
            rest("spoon_rest", _spoon_rest(variant), (dest, -y))
            self.distractors.append(
                ra.Place(
                    "cup_by_spoon", load("espresso_cup", 0.94), tuple(point(0, -0.078)), base.yaw
                )
            )
            size = (0.90, 0.96, 1.0)[variant]
            carry(
                self.item,
                _tableware(_spoon(), variant, size),
                (x, y),
                (dest, -y, 0.008),
                0.016 * size,
            )
        elif action == "sort_produce":
            self.instruction = (
                "Put the tomato on the blue dish, then put the lime on the white dish."
            )
            self.pickup_support = "produce_basket"
            source = sign * (0.117, 0.16, 0.205)[variant]
            rest(self.pickup_support, _basket(), (source, 0))
            side = 1 if variant == 1 else -1
            self.contact_wells = {}
            for name, color, dy in (("blue_dish", BLUE, side), ("white_dish", WHITE, -side)):
                dish = ra.Place(name, _saucer(color), tuple(point(dest, dy * 0.075)), base.yaw)
                places[name] = dish
                self.contact_wells[name] = _well(dish)
                fixed.append(self.contact_wells[name])
            first = -1 if variant == 2 else 1
            carry(
                self.item,
                load("salad_tomato", (0.72, 0.78, 0.86)[variant], slot=self.item),
                (source, first * 0.052, 0.004),
                (dest, side * 0.075, 0.006),
                0.021,
            )
            carry(
                "lime",
                load("lime", (0.85, 0.91, 0.97)[variant]),
                (source, -first * 0.052, 0.004),
                (dest, -side * 0.075, 0.006),
                0.022,
            )
        elif action == "serve_coffee":
            self.instruction = "Set one espresso cup on the far cork coaster, then put the other on the near coaster."
            size = (0.90, 0.96, 1.02)[variant]
            for i, side in enumerate((-1, 1)):
                dx = side * (0.04, -0.032, 0.012)[variant]
                rest(("far_coaster", "near_coaster")[i], _coaster(), (dest + dx, side * 0.075))
                carry(
                    (self.item, "cup_two")[i],
                    _tableware(load("espresso_cup"), variant, size),
                    (x - dx, side * 0.075),
                    (dest + dx, side * 0.075, 0.006),
                    0.029 * size,
                )
        elif action == "select_tomato":
            from .ingredients import tomato_description, tomato_positions

            fruit = ingredients[self.item]
            cue = tomato_description(fruit["color"], fruit["shape"])
            self.instruction = (
                f"Pick up the {cue} tomato from the three on the counter and hold it up. "
                "Leave the other two in place."
            )
            positions = tomato_positions(seed)
            self.candidates = tuple(positions)
            source = positions.pop(self.item)
            carry(self.item, load("salad_tomato"), source, source, fruit["grip_height_mm"] / 1000)
            for name, pos in positions.items():
                asset = load("salad_tomato", slot=name)
                self.distractors.append(ra.Place(name, asset, tuple(point(*pos)), base.yaw))
        elif action == "select_apple":
            self.instruction = "Pick the red apple from the mixed fruit and hold it up. Leave the other fruit in place."
            carry(self.item, load("apple", 0.8), (x, y), (dest, 0), 0.031)
            for name, dx, dy in (
                ("lime", -0.19, 0.048),
                ("pear", 0, -0.055),
                ("apricot", 0.18, 0.05),
            ):
                if abs(dx - x) < 0.10:
                    dx = -0.075 * sign
                places.pop(name, None)
                self.distractors.append(ra.Place(name, load(name), tuple(point(dx, dy)), base.yaw))
        elif action == "stack_plates":
            self.instruction = (
                "Pick up the blue dipping plate, center it over the white plate and stack them."
            )
            self.receiver = self.pad = rest("white_plate", _fixed(_plate(WHITE)), (dest, -y))
            carry(self.item, _plate(), (x, y), (dest, -y, 0.032), 0.016)
        elif action == "set_place":
            self.instruction = "Set a place at the counter. Put down the blue plate, then the cup beyond it and the spoon to the right."
            source = sign * (0.155, 0.120, 0.180)[variant]
            center = -sign * (0.135, 0.142, 0.109)[variant]
            carry(self.item, _plate(), (source, y), (center, 0.055), 0.016)
            carry(
                "porcelain_demitasse",
                load("porcelain_demitasse"),
                (source, -0.096),
                (center, -0.085),
                0.036,
            )
            carry(
                "soup_spoon",
                _spoon(),
                (source + sign * 0.085, 0.012),
                (center + 0.094, 0.018),
                0.016,
            )
        elif action == "basket_tomatoes":
            self.instruction = (
                "Move the three tomatoes from the wire basket into the bowl, one at a time."
            )
            source = sign * (0.117, 0.16, 0.205)[variant]
            rest("produce_basket", _basket(), (source, 0))
            self.receiver = ra.Place(
                "large_bowl", load("bowl", 1.18), tuple(point(dest, 0)), base.yaw
            )
            places[self.receiver.name] = self.receiver
            self.pad = _well(self.receiver)
            fixed.append(self.pad)
            for i, slot in enumerate(((-1, 0, 1), (1, 0, -1), (0, -1, 1))[variant]):
                carry(
                    f"tomato_{i + 1}",
                    load("salad_tomato", 0.72, slot=f"tomato_{i + 1}"),
                    (source, slot * 0.077, 0.004),
                    (dest, slot * 0.049, 0.012 * 1.18),
                    0.021,
                )
        elif action == "nest_bowls":
            self.instruction = (
                "Lift the small bowl, align it with the larger bowl and nest it inside."
            )
            outer = load("bowl", 0.88)
            self.receiver = ra.Place("large_bowl", outer, tuple(point(dest, -y)), base.yaw)
            places[self.receiver.name] = self.receiver
            self.pad = _well(self.receiver)
            fixed.append(self.pad)
            carry(self.item, load("ramekin", 0.70), (x, y), (dest, -y, 0.012 * 0.88), 0.024)
        else:
            raise ValueError(action)
        # Sight along the pickup side so that the first transfer does not
        # block the next object when the empty arm comes back across.
        # Keep the standard head mount for dining rows where the last
        # supply sits across the arm. Switching sides can hide the napkin
        # behind the spoon, the second ingredient behind the brush or the
        # final tomato behind the wrist during the fourth board placement.
        standard_mount = activity and (
            (activity.site == "table" and len(loads) == 3)
            or activity.goal in {"formal_place", "oiled_breakfast", "caprese_board"}
        )
        # On a long prep board the third ingredient can be hidden by the
        # forearm as the second is set down. Look along the entire row.
        side_limit = (
            0
            if activity and (activity.site in {"meal", "sequence"} or activity.goal == "bonbon_box")
            else -0.14
        )
        first = (np.asarray(loads[0][0].center) - mid) @ base.root[:3, :3]
        side = first[0]
        if activity and activity.goal == "dessert_change":
            # The first pickup is centered. Look from the dessert side
            # when the spreader is placed on the opposite return tray.
            side = (np.asarray(loads[2][0].center) - mid) @ base.root[:3, 0]
        if activity and activity.goal in {"cookie_tin", "covered_steamer"}:
            # Look across the supply board as the first grip opens over the parked lid.
            side = -side
        if activity and activity.goal == "breakfast_swap" and first[1] > 0.035:
            # The near plate sits between the wrist and the far roll
            # as the egg is parked. Look in from the roll side.
            side = -side
        if len(loads) > 1 and not standard_mount and side < side_limit:
            sensors = tuple(
                replace(m, eye_m=(-0.26, *m.eye_m[1:])) if m.name == "onboard" else m
                for m in base.asset.sensors
            )
            base = replace(base, asset=replace(base.asset, sensors=sensors))
            places[base.name] = base
        self._mount(base)
        self.bodies = tuple(p.name for p, _, _ in loads) + tuple(p.name for p in self.distractors)
        self.items = tuple(p.name for p, _, _ in loads)
        objects = [p for p, _, _ in loads] + self.distractors
        self.places = (*places.values(), *objects)
        self.goals = [g for _, g, _ in loads]
        if hasattr(self, "visits"):
            from .sequences import expand

            self._plan(base, expand(self.visits, loads))
        else:
            self._plan(base, loads)
        session = self.arm.connect(
            [base, counter, *fixed, *objects],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            # Keep an idle tool or an assembled waffle at rest through
            # the next operation. Under-resolved friction accumulates creep.
            iterations=32
            if getattr(activity, "second", None) or self.destination == "waffle_pair"
            else 12,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _plan(self, base, loads):
        paths = []
        moves = []
        for p, goal, grip in loads:
            self.operation = self.processes.get(p.name)
            if self.destination == "soup_cover" and p.name != self.item:
                # The goal is already on the pot rim. Cap the clearance above it
                # so the raised wrist stays below the wall units during pickup.
                self.height = 0.083
            self.offset = np.array([0, 0, grip])
            self.landing = goal
            # Lower the workpiece close to the food under it before relaxing
            # the jaws. Even a millimeter drop can knock a light stack askew.
            self.floor = -0.0008 if self.items.index(p.name) in getattr(self, "layers", {}) else 0
            self._route(p.center, base)
            begin = sum(map(len, paths))
            if paths:
                moves.append((begin, 425, False))
            paths.append(self.path)
            steps = self.moves
            if self.hold:
                # Hold a selected tomato directly over its starting point.
                # Moving across the row can roll a heavy fruit out of the pads.
                end = 4 if self.action == "select_tomato" else 5
                steps = steps[:end] + [(steps[end - 1][0], 250, True)]
            moves.extend((begin + i, t, g) for i, t, g in steps)
        self.path = np.vstack(paths)
        self.moves = moves
        self.landing = self.goals[0]
        self.steps = sum(t for _, t, _ in moves)

    def score(self, data):
        if hasattr(self, "visits"):
            from .sequence_score import score_sequence

            return score_sequence(self, data)
        ticks = []
        errors = []
        events = {}

        def result(failure):
            return dict(
                passed=failure is None,
                failure=failure,
                events=events,
                step_ticks=ticks,
                destination=self.destination,
                workpieces=list(self.items),
                **({"candidates": list(self.candidates)} if hasattr(self, "candidates") else {}),
                errors_m=errors,
                **(
                    {
                        "result_label": "Held clear" if self.hold else "Placed on target",
                        "object_variant": self.seed % 3,
                    }
                    if self.action in JOBS or self.action in ACTIVITIES
                    else {}
                ),
            )

        if not np.allclose(data["q"][:, self.locked], self.start[self.locked], atol=1e-7, rtol=0):
            return result("base_or_torso_moved")
        for i, name in enumerate(self.bodies):
            p = next(p for p in self.places if p.name == name)
            inv = np.linalg.inv(body_frame(p.asset)[0])
            rotation = data["rotation"][:, i]
            root = data["position"][:, i] + rotation @ inv[:3, 3]
            support = data["support_n"][:, i] > 0.1
            if i >= len(self.items):
                if np.linalg.norm(root - root[0], axis=1).max() > 0.005:
                    return result("disturbed_" + name)
                continue
            jaw = data["jaw_n"][:, i]
            held = (jaw > 0.2).all(axis=1)
            released = (jaw < 0.05).all(axis=1)
            start = ticks[-1] + 1 if ticks else 0
            grasp = _first(held, after=start)
            events["grasp_" + name] = grasp
            if (
                grasp is None
                or not support[max(1, grasp - 35) : grasp].any()
                or not released[:start].all()
                or np.linalg.norm(root[:grasp] - root[0], axis=1).max() > 0.005
            ):
                return result("invalid_pickup_" + name)
            lifted = held & ~support & (root[:, 2] >= root[0, 2] + 0.08)
            lift = _first(lifted, after=grasp)
            if lift is None:
                return result("no_lift_" + name)
            if self.hold:
                if not held[grasp:].all() or not lifted[-125:].all():
                    return result("lost_" + name)
                ticks.extend([grasp, len(held) - 1])
                continue
            delta = root - self.goals[i]
            distance = np.linalg.norm(delta[:, :2], axis=1)
            errors.append(float(distance[-1]))
            ticks.append(lift)
            operation = self.processes.get(name)
            if operation:
                if hasattr(operation, "measure_contact"):
                    evidence = operation.measure_contact(root, held, data["support_n"][:, i], lift)
                else:
                    evidence = operation.measure(root, held & ~support, lift)
                if evidence is None:
                    return result("incomplete_process_" + name)
                events["process_" + name] = evidence
                ticks.extend(evidence["ticks"])
            approach = _first(lifted & (distance < 0.025), after=ticks[-1])
            if approach is None:
                return result("not_aligned_" + name)
            if (len(self.items) == 1 and not operation) or self.action == "set_place":
                ticks.append(approach)
            release = np.flatnonzero(~held[grasp:])
            if not len(release):
                return result("not_released_" + name)
            loss = grasp + release[0]
            if loss <= approach or abs(delta[loss, 2]) > 0.006 or distance[loss] > 0.012:
                return result("dropped_" + name)
            secure = (
                support
                & released
                & (distance < 0.012)
                & (abs(delta[:, 2]) < 0.002)
                & ((rotation @ inv[:3, 2])[:, 2] > 0.98)
            )
            speed = np.linalg.norm(data["velocity"][:, i], axis=1)
            layers = getattr(self, "layers", {})
            if i in layers or i in layers.values():
                place = _settled_layer(data, layers, i, root, secure, speed, loss)
            else:
                stable = secure & (speed < 0.01)
                place = _first(stable, after=loss)
                if place is not None and not stable[place:].all():
                    place = None
            if place is None:
                return result("displaced_" + name)
            ticks.append(place)
        if data["contact_n"].max() > 0.1:
            return result("jaw_hit_fixture")
        if not _clear(self, data, moving=self.bodies):
            return result("scenery_overlap")
        return result(None)


def _well(receiver):
    """Contact floor and lip follow the bowl's revolved interior."""
    glaze = next(p for p in receiver.asset.parts if p.name == "glaze")
    floor = glaze.center[2] + glaze.profile[-1][1]
    radius, _, height = receiver.asset.bounds[1]
    parts = [ra.Part("floor", (0, 0, floor / 2), (radius, floor), WHITE)]
    for i in (0, 1):
        for sign in (-1, 1):
            pos = [0, 0, (height + floor) / 2]
            size = [2 * radius, 2 * radius, height - floor]
            pos[i] = sign * (radius - 0.005)
            size[i] = 0.01
            parts.append(ra.Part("wall_" + str(len(parts)), tuple(pos), tuple(size), WHITE))
    return replace(receiver, asset=ra.Asset("well", parts))
