"""Open the dishwasher, load a plate from the adjacent counter and close it."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from roboassets.dynamics import Spring

from . import DT, cabinet, drawer
from .handle import HandleStation, solve_path
from .loading import _counter, _tines, plate_stand, side_plate
from .racks import rack_asset
from .transfers import TransferPlan, _park, _point
from .wide_close import raised_bay


class LoadDishwasher(HandleStation):
    sample_spacing = 1.0
    opening = approach = 0.0
    closing = False
    grip_n = 7.0
    destination = "dishwasher_rack"
    instruction = "Open the dishwasher, pull out the lower rack, load the plate from the counter, slide the rack back and close the door."
    secondary_surfaces = {"rack": ("rim_0_0", (0.017, 0.008, 0.008))}

    def __init__(self, seed, room, target, design):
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
        # A single preloaded spring throughout. Gravity opens the released
        # door to 83 degrees, the closer takes over near the end of the push.
        pull = next(p for p in unit.asset.parts if p.name == "pull")
        door = replace(
            hinge, handle=pull.center, spring=Spring(8.6, rest=-0.26), damping=3.0, resistance=0.22
        )
        asset = rack_asset(replace(unit.asset, joints=(door,)), lower=True, moving_door=True)
        rack = asset.joints[0]
        rack = replace(rack, handle=(side * abs(rack.handle[0]), *rack.handle[1:]))
        basket = next(p for p in asset.parts if p.name == "basket_0")
        guide = (side * 0.14, -0.118, basket.center[2] + basket.half[2])
        tines = tuple(replace(g, link="rack", mass=0.012) for g in _tines(guide))
        unit = replace(
            unit, asset=replace(asset, parts=(*asset.parts, *tines), joints=(rack, door))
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
        sensors = tuple(
            replace(
                m, eye_m=(side * 0.25, -0.13, 0.79), target_m=(side * 0.32, -0.53, 0.0), fovy_deg=78
            )
            if m.name == "onboard"
            else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        places[base.name] = base
        self.plate = ra.Place(target.asset, side_plate(), tuple(point), base.yaw)
        self.places = (*places.values(), self.plate)
        self._mount(base)
        self._plan(unit, door, rack, side)
        session = self.arm.connect(
            [base, unit, counter, self.plate],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _plan(self, unit, door, rack, side):
        # Solve from the left and reflect the arm around the chassis
        # sagittal plane for a counter on the opposite side.
        base = self.arm.base
        local = np.linalg.inv(base.root) @ unit.root
        local[0, 3] = -abs(local[0, 3])
        origin = replace(unit, center=tuple((base.root @ local)[:3, 3]))
        opening = cabinet._path(
            self.arm,
            origin,
            door,
            -1,
            np.deg2rad(32),
            0.216,
            grip_point=(-0.17, *door.handle[1:]),
            lower=True,
        )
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
        close = self._close(local, door)
        pick = unit.root[:3, :3].T @ (np.array(self.plate.center) - unit.center)
        pick[0] = -abs(pick[0])
        self.landing = _point(origin, (-abs(self.guide[0]), self.guide[1] - 0.30, self.guide[2]))
        self.torso, self.height, self.floor = 0.156, 0.104, 0.0
        self.offset = np.array([0, 0, 0.136])
        TransferPlan._carry(self, _point(origin, pick), base, 0.115)
        carry, moves = self.path, self.moves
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
            (8, 225, False),
            (8, 125, True),
            (48, 600, True),
            (48, 75, True),
            (48, 15, False),
            (56, 200, False),
            (56, 810, False),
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
        self.moves.extend(
            [
                *((c + i, t, g) for i, t, g in moves),
                (r, 1000, False),
                (r + 16, 475, False),
                # The rack rolls forward as the plate seats. Regrasp
                # 7.5 mm beyond the unloaded rim before pushing back.
                (r + 23.25, 175, False),
                (r + 23.25, 125, True),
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

    def _close(self, local, door):
        def goal(angle, offset):
            point = (local @ door.transform(np.deg2rad(angle)) @ [-0.24, *self.push_edge[1:], 1])[
                :3
            ]
            return np.column_stack((np.eye(3), point + [0, offset + 0.008, 0.1034]))

        goals = (
            [goal(82.9, d) for d in np.linspace(0.045, 0, 9)[:-1]]
            + [goal(q, 0) for q in np.linspace(82.9, 12, 61)]
            + [goal(12, d) for d in np.linspace(0, 0.09, 9)[1:]]
        )
        return solve_path(
            self.arm,
            dict(torso=0.0, finger_joint1=-0.024, finger_joint2=0.024),
            np.array([-1.5, 2.07, 0.0, 0.06, 0.0, 1.99, -1.5]),
            goals,
        )

    def teacher(self, grip_n, stationary=False):
        limit = min(5.0, grip_n)
        for tick, effort in enumerate(super().teacher(grip_n, stationary)):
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
        if surface == "panel" and (
            part.name.endswith("_pad") or part.name.startswith("finger_joint")
        ):
            return np.all(abs(pos - self.push_edge) < (0.04, 0.04, 0.04))
        return False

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
            ("lift", plate & raised & ~supported, 25),
            ("approach", plate & raised & over, 25),
            ("land", plate & seated, 1),
            ("place", released[:, 1] & seated, 25),
            ("grasp_loaded_rack", rim & extended, 25),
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
            or not extended[events["extend"] : events["grasp_loaded_rack"]].all()
        ):
            failure = "premature_closure"
        elif (
            not rim[events["grasp_rack"] : events["extend"]].all()
            or not rim[events["grasp_loaded_rack"] : events["push_rack"]].all()
        ):
            failure = "lost_rack"
        elif not plate[events["lift"] : events["land"]].all():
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
            peak_angle_rad=float(door.max()),
            door_angle_rad=float(door[-1]),
            rack_opening_m=float(rack.max()),
            placement_error_m=float(error[-1]),
        )
