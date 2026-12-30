"""Stock a closed refrigerator in one continuous mobile manipulation rollout."""

from dataclasses import replace

import numpy as np

from . import DT
from .cabinet import _path
from .drive import StraightDrive
from .handle import HandleStation
from .transfers import TransferPlan


class StockStation(HandleStation):
    sample_spacing = 1.0
    approach = opening = 0.0
    closing = False
    grip_n = 8.0
    instruction = (
        "Open the refrigerator, pick up the bottle from the counter, approach the "
        "refrigerator, place the bottle on the shelf and close the door."
    )

    def __init__(self, seed, room, target, design, *, retrieve=False, rolling=False):
        self.retrieve = retrieve
        self.seed, self.room, self.design = seed, room, design
        plan = TransferPlan(
            seed,
            room,
            replace(target, destination="refrigerator_shelf"),
            design,
            "put_bottle_in_fridge",
            articulated=True,
        )
        park, counter, self.bottle = plan.contacts
        fridge = plan.receiver
        (joint,) = fridge.asset.joints
        self.component = fridge, joint
        self.receiver = self.pad = fridge
        self.support = fridge.name
        self.pickup_support = counter.name
        self.destination, self.landing = plan.destination, plan.landing
        self.initial_handle = (fridge.root @ [*joint.handle, 1])[:3]
        self.item = f"{fridge.name}.{joint.name}"
        self.bodies = (self.bottle.name,)
        self.items = (self.item, *self.bodies)

        # Start farther back for the swing. Both the drive and the arm stay
        # connected throughout, including during the two grip changes.
        advance = plan.stock.door_distance - park.root[:3, 1] @ (
            park.root[:3, 3] - fridge.root[:3, 3]
        )
        base = replace(park, center=tuple(park.root[:3, 3] + advance * park.root[:3, 1]))
        self.places = tuple(base if p is park else p for p in plan.places)
        self._mount(base)
        self.drive = StraightDrive(self.arm)
        door = _path(
            self.arm, fridge, joint, plan.side, np.deg2rad(plan.stock.opening_deg), plan.torso
        )
        door[:, self.jaws] = 0
        self.start = door[0]
        self._sequence(door, plan, advance, rolling=rolling)
        if retrieve:
            self.instruction = (
                "Open the refrigerator, take the bottle off the shelf, back out, "
                "set it on the counter and close the refrigerator."
            )
            self.destination = "counter"
            self.receiver = self.pad = counter
            self.pickup_support = fridge.name
            original = self.bottle
            self.bottle = replace(original, center=tuple(self.landing))
            self.landing = np.asarray(original.center)
            self.places = tuple(self.bottle if p is original else p for p in self.places)
        if plan.freezer:
            self.fixture = "freezer_shelf"
            self.destination = "counter" if retrieve else "freezer_shelf"
            self.instruction = (
                "Open the freezer, lift out the sorbet tub, put it on the counter and shut the freezer."
                if retrieve
                else "Open the freezer, pick up the sealed food container, put it on the middle shelf and close the freezer."
            )
        session = self.drive.arm.connect(
            [base, fridge, counter, self.bottle],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _sequence(self, door, plan, advance, *, rolling):
        # Back clear of the door before rotating to the counter. Retrace
        # the elevated carry after release, skipping both vertical descents.
        cargo = plan.path.copy()
        cargo[:, :2] = advance / self.drive.radius
        turn = np.vstack((door[-1], cargo[0]))
        turn[:, :2] = -plan.stock.retreat / self.drive.radius
        high, _, _, raised, out, across, above = [m[0] for m in plan.moves[:7]]
        # Draw the base away during lift-out then roll up to the open shelf.
        excursion = plan.stock.loaded_approach
        cargo[raised : above + 1, :2] -= (
            np.interp(
                np.arange(raised, above + 1),
                [raised, out, across, above],
                [0, excursion, excursion, 0],
            )[:, None]
            / self.drive.radius
        )
        moves = plan.moves.copy()
        shelf_ticks = plan.stock.rolling_reach_ticks if rolling and self.retrieve else 0
        if shelf_ticks:
            # A saturated shoulder steers the rolling chassis. Match the
            # empty reach to the loaded return before reversing the plan.
            moves[6] = (above, shelf_ticks, True)
        if plan.stock.seating_ticks and not self.retrieve:
            # On the deeper shelves, finish the forward roll while the bottle
            # is supported. Ease the base back as the open hand rises.
            drop = moves[8][0]
            cargo = np.insert(cargo, drop + 1, cargo[drop], axis=0)
            roll = plan.stock.seating_m
            cargo[drop + 1 :, :2] += (
                np.linspace(roll, 0, len(cargo) - drop - 1)[:, None] / self.drive.radius
            )
            moves[9:] = [(drop + 1, plan.stock.seating_ticks, True)] + [
                (index + 1, ticks, held) for index, ticks, held in moves[9:]
            ]
            self.landing = self.landing - roll * self.arm.base.root[:3, 1]
        if self.retrieve:
            # Allow for the forward tilt of the loaded wrist.
            cargo[: raised + 1, :2] -= (0.025 if self.seed % 3 == 1 else 0.015) / self.drive.radius
            if rolling:
                # Blend the offset over the whole reach in both directions.
                # A step at the lift point saturates the drive and steers it.
                cargo[raised : out + 1, :2] = np.linspace(
                    cargo[raised, :2], cargo[out, :2], out - raised + 1
                )
        self.path = np.vstack(
            (
                door,
                turn,
                cargo,
                cargo[above : raised - 1 : -1],
                cargo[high::-1],
                turn[::-1],
                door[::-1],
            )
        )
        grip, release, end = 8, len(door) - 9, len(door) - 1
        opening = [
            (grip, 225, False),
            (grip, 125, True),
            (release, 900, True),
            (release, 100, True),
            (release, 100, False),
            (end, 175, False),
            (end, 250, False),
        ]
        approach = [(end + 1, 625, False), (end + 2, 1050, False), (end + 3, 750, False)]
        transfer = [(end + 3 + i, n, held) for i, n, held in moves]
        self.carry_start = sum(n for _, n, _ in opening)
        self.carry_end = self.carry_start + sum(n for _, n, _ in approach + transfer)
        i = end + 3 + len(cargo)
        retreat = [
            (i, 150, False),
            (i + above - across, shelf_ticks or 450, False),
            (i + above - out, 525, False),
            (i + above - raised, 400, False),
        ]
        i += above - raised + 1
        retreat += [
            (i, 150, False),
            (i + high, 350, False),
            (i + high + 1, 750, False),
            (i + high + 2, 1050, False),
        ]
        i += high + 3
        closing = [(i, 625, False), *((i + k, n, held) for k, n, held in opening[:-1])]
        self.moves = opening + approach + transfer + retreat + closing
        if self.retrieve:
            # Approach the shelf empty, then carry on the return stroke. Reverse
            # the reference waypoints only. The world always integrates forward.
            a = len(opening + approach)
            b = a + len(transfer + retreat) - 2
            indices = [self.moves[a - 1][0], *(i for i, _, _ in self.moves[a:b])]
            left, right = indices[0], indices[-1]
            self.path[left : right + 1] = self.path[left : right + 1][::-1]
            self.moves[a:b] = [
                (left + right - i, ticks, grip)
                for i, (_, ticks, grip) in zip(indices[-2::-1], self.moves[a:b][::-1], strict=True)
            ]
            # Roll the gripper gently back over the supported base before
            # releasing, to remove the tilt acquired during extraction.
            release = b - 3
            index = self.moves[release][0]
            roll = (0.019, 0.023, 0.014)[self.seed % 3]
            self.path[index:, :2] += (
                np.interp(
                    np.arange(index, len(self.path)), [index, right, right + 1], [roll, 0, 0]
                )[:, None]
                / self.drive.radius
            )
            self.path = np.insert(self.path, index, self.path[index], axis=0)
            self.path[index, :2] -= roll / self.drive.radius
            self.moves[release:] = [(index + 1, 350, True)] + [
                (i + 1, n, g) for i, n, g in self.moves[release:]
            ]
            self.carry_end = sum(n for _, n, _ in self.moves[: b + 1])
        self.steps = sum(n for _, n, _ in self.moves)

    def teacher(self, grip_n, stationary=False):
        for tick, effort in enumerate(super().teacher(grip_n, stationary)):
            if self.carry_start <= tick < self.carry_end:
                state = self.world.observe()
                offset = state["arm.q"][self.jaws].mean()
                speed = state["arm.v"][self.jaws].mean()
                force = min(grip_n, 5.0)
                correction = np.clip(850 * offset + 15 * speed, -force, force)
                limit = self.model.effort[self.jaws]
                effort[self.jaws] = np.clip(
                    np.clip(effort[self.jaws], -force, force) - correction, -limit, limit
                )
            yield effort

    def score(self, data):
        """Require measured milestones in order, independent of reference times."""
        return score_storage(self, data, self.bottle, retrieve=self.retrieve)


def score_storage(station, data, payload, *, retrieve=False):
    """Check a continuous handle, payload and handle sequence from contact traces."""
    from roboassets.solids import body_frame

    from .outcomes import _clear, _first

    angle = data["travel"]
    shut = abs(angle) < np.deg2rad(1)
    fixture = getattr(station, "fixture", station.destination)
    overhead = fixture in {"upper_cabinet", "microwave"}
    wide = angle >= np.deg2rad(80 if fixture == "microwave" else 50)
    handle, cargo = data["jaw_n"].transpose(1, 0, 2)
    grasp = (handle > 0.2).all(axis=1)
    free = (handle < 0.05).all(axis=1)
    held = (cargo > 0.2).all(axis=1)
    released = (cargo < 0.05).all(axis=1)
    supported = data["support_n"][:, 0] > 0.1
    rotation = data["rotation"][:, 0]
    inv = np.linalg.inv(body_frame(payload.asset)[0])
    root = data["position"][:, 0] + rotation @ inv[:3, 3]
    rise = root[:, 2] - root[0, 2]
    offset = root - station.landing
    distance = np.linalg.norm(offset[:, :2], axis=1)
    upright = (rotation @ inv[:3, 2])[:, 2] > 0.98
    slow = np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.01
    seated = supported & (distance < 0.025) & (abs(offset[:, 2]) < 0.002)
    settled = seated & upright & released & slow
    wheels = station.drive.travel(data["q"])
    events = {}

    def result(error):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            step_ticks=[events.get(k) for k in ("open", "lift", "approach", "place", "close")],
            destination=station.destination,
            source=getattr(station, "fixture", "refrigerator_shelf") if retrieve else "counter",
            peak_rise_m=float(rise.max()),
            placement_error_m=float(distance[-1]),
            door_angle_rad=float(angle[-1]),
            peak_angle_rad=float(angle.max()),
            base_excursion_m=float(np.ptp(wheels)),
        )

    def event(name, mask):
        after = next(reversed(events.values())) + 1 if events else 0
        events[name] = _first(mask, after=after)
        return events[name] is not None

    if not shut[0] or np.linalg.norm(root[0] - payload.center) > 0.002:
        return result("invalid_start")
    if (
        not event("pull", shut & grasp)
        or not event("swing", wide & grasp)
        or not event("open", wide & free)
    ):
        return result("door_not_opened")
    if (
        not grasp[events["pull"] : events["swing"] + 1].all()
        or not released[: events["open"]].all()
    ):
        return result("invalid_opening_grasp")
    lift = 0.02 if overhead and retrieve else 0.08
    if not event("grasp", held & supported) or not event(
        "lift", held & ~supported & (rise >= lift)
    ):
        return result("no_shelf_pickup" if retrieve else "no_counter_pickup")
    if np.linalg.norm(root[events["grasp"]] - root[0]) > 0.01:
        return result("disturbed_before_pickup")
    if overhead:
        if not event("approach", held & ~supported & (offset[:, 2] > 0.02) & (distance < 0.075)):
            return result("missed_shelf")
        if np.ptp(wheels[events["open"] : events["grasp"]]) < 0.35:
            return result("missing_counter_approach")
    else:
        advance = np.zeros_like(wheels)
        start = events["lift"]
        advance[start:] = wheels[start:] - np.minimum.accumulate(wheels[start:])
        if not event("approach", held & ~supported & (advance >= 0.05) & (distance < 0.08)):
            return result("missing_loaded_approach")
    # On a tilted landing the foot touches at its edge first. Require
    # sustained upward support at the target before the jaws separate,
    # then the tighter flat-foot height test throughout door closure.
    touch = seated
    if retrieve:
        touch = (
            supported
            & (distance < 0.025)
            & (abs(offset[:, 2]) < 0.003)
            & ((rotation @ inv[:3, 2])[:, 2] >= np.cos(np.deg2rad(5)))
        )
    if not event("land", touch & held) or not held[events["grasp"] : events["land"] + 1].all():
        return result("dropped_before_counter" if retrieve else "dropped_before_shelf")
    if not event("place", settled) or not event("push", wide & grasp):
        return result("placement_or_regrasp_failed")
    if (
        not wide[events["open"] : events["push"] + 1].all()
        or not free[events["grasp"] : events["place"]].all()
    ):
        return result("premature_close")
    if not event("shut", shut & grasp) or not event("close", shut & free):
        return result("door_not_closed")
    if (
        not grasp[events["push"] : events["shut"] + 1].all()
        or not (shut & free)[events["close"] :].all()
    ):
        return result("lost_closing_grasp")
    if not settled[events["place"] :].all():
        return result(
            {"upper_cabinet": "cup_displaced", "microwave": "ramekin_displaced"}.get(
                fixture, "container_displaced" if fixture == "freezer_shelf" else "bottle_displaced"
            )
        )
    if overhead and np.ptp(wheels[events["place"] : events["push"]]) < 0.35:
        return result("missing_door_approach")
    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    if not _clear(station, data):
        return result("scenery_overlap")
    return result(None)
