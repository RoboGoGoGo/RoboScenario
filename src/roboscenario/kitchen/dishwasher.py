"""Open the dishwasher, load a plate from the adjacent counter and close it."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT, drawer
from .handle import STEP, solve_path
from .loading import _counter, _tines, plate_stand, side_plate
from .racks import rack_asset
from .transfers import TransferPlan, _park, _point
from .wide_close import DropDoorTransfer, raised_bay


class LoadDishwasher(DropDoorTransfer):
    grip_n = 7.0
    carry_height = 0.104
    destination = "dishwasher_rack"
    instruction = "Open the dishwasher, pull out the lower rack, load the plate from the counter, slide the rack back and close the door."
    secondary_surfaces = {"rack": ("rim_0_0", (0.017, 0.008, 0.008))}

    def __init__(self, seed, room, target, design, *, unload=False, rolling=False):
        self.unload = unload
        self.rolling = rolling
        if unload:
            self.destination = "counter"
            self.instruction = (
                "Open the dishwasher, pull out the lower rack, transfer the plate to the "
                "drying stand on the counter, return the rack and close the door."
            )
        self.seed, self.room, self.design = seed, room, design
        room_places = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        room_places, unit, hinge = raised_bay(room_places, "dishwasher")
        places = {
            p.name: p
            for p in room_places
            if not p.name.startswith(unit.name + "__") and p.name != target.asset
        }
        counter, cap, side = _counter(places, unit)
        counter, point = plate_stand(places, counter, cap, side, seed)
        door = self.balanced_hinge(unit, hinge)
        asset = rack_asset(unit.asset, lower=True, moving_door=True)
        rack = asset.joints[0]
        rack = replace(rack, handle=(side * abs(rack.handle[0]), *rack.handle[1:]))
        basket = next(p for p in asset.parts if p.name == "basket_0")
        guide = (side * 0.14, -0.118, basket.center[2] + basket.half[2])
        tines = tuple(replace(g, link="rack", mass=0.012) for g in _tines(guide))
        # Stage the removable inserts in the rear half of the lower rack.
        # The front row needs room for the plate guides and both gripper pads.
        parts = tuple(
            replace(p, center=(p.center[0], -p.center[1], p.center[2]))
            if p.link == "rack" and p.name in {"cutlery", "plate_dividers"}
            else p
            for p in asset.parts
        )
        # Replace only the task joints. Keep the upper basket, spray arm and
        # spring keys on their original links, including during replay.
        other = tuple(j for j in asset.joints if j.name not in ("rack", "door"))
        unit = replace(
            unit, asset=replace(asset, parts=(*parts, *tines), joints=(rack, door, *other))
        )
        places[unit.name] = unit
        self.receiver = self.pad = unit
        self.component = unit, door
        self.support, self.pickup_support = unit.name, counter.name
        self.item = unit.name + ".door"
        self.items = (self.item, target.asset, unit.name + ".rack")
        self.bodies = (target.asset,)
        self.initial_handle = _point(unit, (side * 0.17, *door.handle[1:]))
        self.push_edge = (side * 0.24, *hinge.handle[1:])
        self.guide = np.array(guide)
        base = _park(places, unit, (side * 0.575, -0.96))
        eye = (side * 0.25, -0.13, 0.79)
        if unload:
            # View the loaded rack from the counter side. Shift outward
            # when the stand sits close to the dishwasher.
            offset = abs(unit.root[:3, 0] @ (point - unit.center))
            eye = (-side * 0.29, -0.10, 0.73) if offset < 0.50 else (-side * 0.23, -0.12, 0.71)
        sensors = tuple(
            replace(m, eye_m=eye, target_m=(side * 0.32, -0.53, 0.0), fovy_deg=78)
            if m.name == "onboard"
            else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        places[base.name] = base
        self.plate = ra.Place(target.asset, side_plate(), tuple(point), base.yaw)
        self._mount(base)
        self._plan(unit, door, rack, side)
        if unload:
            self.pickup_support = unit.name
            self.plate = replace(self.plate, center=tuple(self.landing))
            self.landing = np.array(point)
        self.places = (*places.values(), self.plate)
        arm = self.drive.arm if hasattr(self, "drive") else self.arm
        session = arm.connect(
            [base, unit, counter, self.plate],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
            fingertip=getattr(self, "press_keys", False),
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _plan(self, unit, door, rack, side):
        base = self.arm.base
        origin, opening, close = self.door_paths(unit, door)
        slide = drawer._path(
            self.arm, _point(origin, (-abs(rack.handle[0]), *rack.handle[1:])), raised_rim=True
        )
        # Back away from the rim before raising the wrist over the basket.
        q = slide[-1]
        mat = self.arm.rig.site_frames(dict(zip(self.model.joint_names, q, strict=True)))["wrist"][
            :3
        ]
        retreat = mat.copy()
        retreat[1, 3] += 0.08
        up = retreat.copy()
        up[2, 3] += 0.38
        exit_path = solve_path(
            self.arm,
            dict(torso=q[2], finger_joint1=-0.011, finger_joint2=0.011),
            q[3:10].copy(),
            [*np.linspace(mat, retreat, 9)[1:], *np.linspace(retreat, up, 17)[1:]],
        )
        slide = np.vstack((slide, exit_path))
        pick = unit.root[:3, :3].T @ (np.array(self.plate.center) - unit.center)
        pick[0] = -abs(pick[0])
        if self.unload:
            # Compensate the tilt picked up during extraction. Seat the bottom
            # edge before opening the fingers, with the plate between both rails.
            pick[1] -= 0.001
        self.landing = _point(origin, (-abs(self.guide[0]), self.guide[1] - 0.30, self.guide[2]))
        self.torso, self.height, self.floor = 0.156, self.carry_height, 0.0
        self.offset = np.array([0, 0, 0.136])
        # Under the mobile arm the tilted plate pushes the free basket
        # outward as its bottom edge straightens. Follow the basket during
        # descent so the plate seats between the tines before the jaws open.
        follow = 0.012 if self.rolling and not self.unload else 0.0
        TransferPlan._carry(self, _point(origin, pick), base, 0.115, release_offset_y=follow)
        carry, moves = self.path, self.moves
        if self.unload:
            # Start above the extended basket. Approach from above the tines
            # and lower the plate gently onto the counter between the rails.
            carry = carry[::-1]
            moves = [
                (24, 625, False),
                (24, 125, True),
                (48, 650, True),
                (72, 550, True),
                (96, 475, True),
                (96, 200, True),
                (96, 125, False),
                (120, 350, False),
                (144, 225, False),
            ]
        self.landing = _point(unit, self.guide)
        turn = np.vstack((slide[8], close[0]))
        turn[:, 2] += 0.14
        a = len(opening)
        c = a + len(slide)
        r = c + len(carry)
        b = r + len(slide) + 9 + len(turn)
        self.path = np.vstack((opening, slide, carry, slide[::-1], slide[:9], turn, close))
        if side > 0:
            self.path[:, 3:10:2] *= -1
        self.start = self.path[0]
        self.moves = [
            *self.opening_moves,
            (a + 8, 1100, False),
            (a, 225, False),
            (a, 125, True),
            (a + 30, 550, True),
            (a + 30, 100, True),
            (a + 30, 125, False),
            (a + 38, 175, False),
            (a + 54, 475, False),
            (c, 1000, False),
        ]
        self.carry_start = sum(n for _, n, _ in self.moves)
        self.carry_end = self.carry_start + sum(n for _, n, _ in moves)
        # The parked loading stroke rolls the basket forward by 7.5 mm.
        # The mobile controller measures the actual rim before closing.
        self.rack_return = len(self.moves) + len(moves) + 2
        rim = r + (24 if self.unload or self.rolling else 23.25)
        self.moves.extend(
            [
                *((c + i, t, g) for i, t, g in moves),
                (r, 1000, False),
                (r + 16, 475, False),
                (rim, 175, False),
                (rim, 125, True),
                (r + 54, 550, True),
                (r + 54, 100, True),
                (r + 54, 125, False),
                (r + 63, 175, False),
                (b - 2, 475, False),
                (b - 1, 1100, False),
                (b, 475, False),
                (b + 8, 175, False),
                (b + 68, 1100, False),
                (b + 76, 200, False),
                (b + 76, 700, False),
            ]
        )
        self.steps = sum(n for _, n, _ in self.moves)

    def _loaded_rack_moves(self):
        """Measure the slide after seating the plate, immediately before regrasp."""
        i = self.rack_return
        yield from self.moves[:i]
        extension = self.world.observe()[self.world.key(self.items[2], "q")]
        # The reversed slide continues straight for another 80 mm beyond
        # nominal extension. Pinch 2.5 mm toward the outside of the rim so
        # the fingers stay on the bar all the way to the closed stop.
        closed = self.moves[i + 2][0]
        reach = closed - (extension + 0.0025) / STEP
        for _, ticks, grasp in self.moves[i : i + 2]:
            yield reach, ticks, grasp
        yield from self.moves[i + 2 :]

    def teacher(self, grip_n, stationary=False):
        limit = min(5.0, grip_n)
        moves = self._loaded_rack_moves() if self.rolling else self.moves
        for tick, effort in enumerate(super().teacher(grip_n, stationary, moves=moves)):
            if not stationary and self.carry_start <= tick < self.carry_end:
                state = self.world.observe()
                correction = np.clip(
                    850 * state["arm.q"][self.jaws].mean() + 15 * state["arm.v"][self.jaws].mean(),
                    -limit,
                    limit,
                )
                effort[self.jaws] = np.clip(effort[self.jaws], -limit, limit) - correction
            yield effort

    def finger_contact(self, part, surface, pos):
        if surface == "rim_0_0" and part.name in {"left_pad", "right_pad"}:
            rim = self.component[0].asset.joints[0]
            return np.all(abs(pos - rim.handle) < (0.02, 0.02, 0.025))
        return super().finger_contact(part, surface, pos)

    def score(self, data):
        from roboassets.solids import body_frame

        from .outcomes import _clear, _first

        door = data["travel"]
        rack = data["other_drawers"][:, 0]
        pull, plate, rim = (data["jaw_n"] > 0.2).all(axis=2).T
        released = (data["jaw_n"] < 0.1).all(axis=2)
        edge = data["edge_n"] > 0.1
        supported = data["support_n"][:, 0] > 0.1
        bank = self.component[0]
        inverse = np.linalg.inv(body_frame(self.plate.asset)[0])
        rotation = data["rotation"][:, 0] @ inverse[:3, :3]
        root = data["position"][:, 0] + data["rotation"][:, 0] @ inverse[:3, 3]
        delta = (root - bank.center) @ bank.root[:3, :3] - self.guide
        delta[:, 1] += rack
        error = np.linalg.norm(delta, axis=1)
        upright = rotation[:, 2, 2] > np.cos(np.deg2rad(6))
        if self.unload:
            in_rack = (error < 0.014) & upright
            delta = root - self.landing
            error = np.linalg.norm(delta, axis=1)
        seated = (error < 0.014) & upright & supported
        wide = door >= np.deg2rad(80)
        extended = rack > 0.28
        raised = root[:, 2] > root[0, 2] + 0.05
        over = np.linalg.norm(delta[:, :2], axis=1) < 0.03
        retracted = rack < 0.015
        shut = door < np.deg2rad(1)
        events = {}
        last = 0
        for key, mask, window in (
            ("grasp_handle", pull & shut, 25),
            ("pull", pull & (door > np.deg2rad(28)), 25),
            ("open", wide & released[:, 0], 25),
            ("grasp_rack", rim & retracted, 25),
            ("extend", rim & extended, 25),
            *([("grasp", plate & in_rack & supported, 1)] if self.unload else []),
            ("lift", plate & raised & ~supported, 25),
            ("approach", plate & raised & over, 25),
            ("land", plate & seated, 1),
            ("place", released[:, 1] & seated, 25),
            ("regrasp_rack", rim & extended, 25),
            ("push_rack", rim & (rack < 0.05), 10),
            ("retract", released[:, 2] & retracted, 25),
            ("edge", edge & wide, 5),
            ("push", edge & (door < np.deg2rad(55)), 5),
            ("close", shut & ~edge, 25),
        ):
            last = _first(mask, after=last, window=window)
            if last is None:
                return dict(passed=False, failure="no_" + key, events=events)
            events[key] = last
        failure = None
        if (
            not shut[0]
            or not retracted[0]
            or not pull[events["grasp_handle"] : events["pull"]].all()
        ):
            failure = "unassisted_opening"
        elif (
            not wide[events["open"] : events["edge"]].all()
            or not extended[events["extend"] : events["regrasp_rack"]].all()
        ):
            failure = "premature_closure"
        elif (
            not rim[events["grasp_rack"] : events["extend"]].all()
            or not rim[events["regrasp_rack"] : events["push_rack"]].all()
        ):
            failure = "lost_rack"
        elif self.unload and not in_rack[: events["grasp"]].all():
            failure = "dislodged_from_rack"
        elif not plate[events.get("grasp", events["lift"]) : events["land"]].all():
            failure = "lost_plate"
        elif not seated[events["place"] :].all() or not released[events["place"] :, 1].all():
            failure = "plate_displaced"
        elif (
            not retracted[events["retract"] :].all()
            or not edge[events["edge"] : events["push"]].all()
        ):
            failure = "incomplete_push"
        elif not shut[last:].all() or edge[last:].any() or not released[last:].all():
            failure = "door_not_settled"
        elif data["contact_n"].max() > 0.1:
            failure = "jaw_hit_fixture"
        elif not _clear(self, data):
            failure = "scenery_overlap"
        return dict(
            passed=failure is None,
            failure=failure,
            events=events,
            step_ticks=[
                events[k]
                for k in ("open", "extend", "lift", "approach", "place", "retract", "close")
            ],
            source="dishwasher_rack" if self.unload else "counter",
            peak_angle_rad=float(door.max()),
            door_angle_rad=float(door[-1]),
            rack_opening_m=float(rack.max()),
            placement_error_m=float(error[-1]),
        )
