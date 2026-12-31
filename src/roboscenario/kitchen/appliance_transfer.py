"""Supported transfers into the espresso bay and along a refrigerator shelf."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT
from .appliance_jobs import HANDLING
from .controls import countertop_bays
from .handle import solve_path
from .layout import NoWorktopError
from .transfers import TransferPlan, _frozen, _park, _point


class ApplianceTransfer(TransferPlan):
    grip_n = 6.0
    floor = 0.0
    torso_locked = False
    articulated = False
    freezer = False

    def __init__(self, seed, room, target, design, action):
        self.seed, self.room, self.design = seed, room, design
        self.action = action
        self.instruction = HANDLING[action].label + "."
        self.item = target.asset
        self.items = self.bodies = (self.item,)
        self.asset = ra.load(self.item, fidelity="L1")
        room_places = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        if action == "organize_refrigerator":
            places = {p.name: p for p in room_places if p.name != self.item}
            self.destination = "shelf_row"
            self.offset = np.zeros(3)
            self._refrigerator_shelf(places)
            fridge = self.receiver
            self.support = fridge.name
            self.grip_n = 8.0
            side = fridge.root[:3, 0] * self.side
            origin = self.landing - side * 0.124
            other = ra.Place(
                "second_bottle", self.asset, tuple(self.landing + side * 0.094), fridge.yaw
            )
            places[other.name] = other
            base = _park(places, fridge, (self.side * 0.105, -0.835))
            item = ra.Place(self.item, self.asset, tuple(origin), fridge.yaw)
            self._mount(base)
            self._route(origin, base)
            self.torso_locked = True
            contacts = [base, fridge, item]
        else:
            places, unit, base, counter, source = self._cup_bay(room_places)
            self.landing = _point(unit, (0, -0.055, 0.04))
            self.support = counter.name
            self.receiver = self.pad = unit
            self.destination = "drip_tray"
            if action == "retrieve_espresso":
                source, self.landing = self.landing, source
                self.support = unit.name
                self.receiver = self.pad = counter
                self.destination = "counter"
                # Approximate the 40 mL serving as an extra 40 g in the cup.
                liquid = ra.Part(
                    "espresso",
                    (0, 0, 0.032),
                    (0.022, 0.001),
                    ra.Finish((80, 38, 20), 0.2),
                    "body",
                    collision=False,
                )
                parts = [
                    replace(p, mass=p.mass + 0.04) if p.collision else p for p in self.asset.parts
                ]
                self.asset = replace(self.asset, parts=(*parts, liquid))
            item = ra.Place(self.item, self.asset, tuple(source), unit.yaw + np.pi)
            # The tilted horizontal grasp puts the standard underside camera
            # below the counter. Mount it above the wrist for both tray moves.
            sensors = tuple(
                replace(m, eye_m=(0, 0.084, -0.038)) if m.name == "wrist" else m
                for m in base.asset.sensors
            )
            base = replace(base, asset=replace(base.asset, sensors=sensors))
            places[base.name] = base
            self._mount(base)
            self._plan_cup(unit, counter, source)
            # A rigid cup spans several 6 mm slots. Use the top plane of
            # the grate for support while retaining every visible slat.
            grate = ra.Part(
                "grate",
                (0, -0.108, 0.037),
                (0.198, 0.124, 0.006),
                ra.Finish((155, 155, 155)),
                visible=False,
            )
            contacts_unit = replace(
                unit,
                asset=ra.Asset(
                    unit.name,
                    (*(p for p in unit.asset.parts if not p.name.startswith("drain")), grate),
                    unit.asset.joints,
                ),
            )
            contacts = [
                base,
                replace(counter, asset=_frozen(counter.asset, {})),
                contacts_unit,
                item,
            ]
        self.places = (*places.values(), item)
        self.steps = sum(n for _, n, _ in self.moves)
        session = self.arm.connect(
            contacts,
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _cup_bay(self, room_places):
        """Require support for the demitasse and space for the offset tray grasp."""
        for room, unit in countertop_bays(room_places, "espresso_machine"):
            places = {p.name: p for p in room if p.name != self.item}
            unit = replace(unit, asset=self._machine(unit.asset))
            places[unit.name] = unit
            source = _point(unit, (-0.20, -0.070, 0))
            counter = next(
                (
                    p
                    for p in places.values()
                    if p.asset.name in ("cabinet", "drawers")
                    and abs(p.bounds[1, 2] - source[2]) < 0.001
                    and np.all(p.bounds[0, :2] < source[:2] - 0.04)
                    and np.all(p.bounds[1, :2] > source[:2] + 0.04)
                ),
                None,
            )
            if counter is None:
                continue
            try:
                base = _park(places, unit, (-0.325, -0.75))
            except NoWorktopError:
                continue
            return places, unit, base, counter, source
        raise NoWorktopError("No accessible counter beside the drip tray")

    @staticmethod
    def _machine(asset):
        return _frozen(asset, {})

    def _plan_cup(self, unit, counter, source):
        self._cup_path(unit, self.action == "retrieve_espresso")

    def _cup_path(self, unit, reverse, tray_xy=(0, -0.055)):
        frame = np.linalg.inv(self.arm.base.root) @ unit.root

        def goal(x, y, z):
            a, b, c = (frame @ [x, y, z, 1])[:3]
            # Tilt the tool so the flange clears the counter and the drip tray.
            u, v = np.cos(0.23), np.sin(0.23)
            return np.array(
                [[-1.0, 0, 0, a], [0, -v, u, b + 0.0934 * u], [0, u, v, c + 0.034 + 0.0934 * v]]
            )

        tray_x, tray_y = tray_xy
        points = [
            goal(-0.20, -0.18, 0),
            goal(-0.20, -0.07, 0),
            goal(-0.20, -0.07, 0.083),
            goal(-0.20, -0.206, 0.083),
            goal(0, -0.206, 0.083),
            goal(tray_x, tray_y, 0.083),
            goal(tray_x, tray_y, 0.041),
            goal(0, -0.206, 0.041),
        ]
        # Allow for the low edge of the tilted cup at the end of the
        # loaded stroke. Release above the support and let gravity seat it.
        landing = 1 if reverse else 6
        points[landing][2, 3] += 0.008
        poses = [points[0]] + [
            q for a, b in zip(points, points[1:]) for q in np.linspace(a, b, 13)[1:]
        ]
        angles = np.array([-1.58046, 1.77304, 0.98321, -0.10624, 2.58985, 0.74402, -0.66272])
        self.path = solve_path(self.arm, dict(torso=0.17), angles, poses)
        if reverse:
            self.path = self.path[::-1]
        if np.any(self.path < self.model.limits[:, 0]) or np.any(
            self.path > self.model.limits[:, 1]
        ):
            raise NoWorktopError("Cup path exceeds arm limits")
        self.start = self.path[0]
        self.moves = [
            (12, 325, False),
            (12, 100, True),
            (24, 275, True),
            (36, 300, True),
            (48, 400, True),
            (60, 325, True),
            (72, 400, True),
            (72, 125, False),
            (84, 375, False),
            (84, 75, False),
        ]

    def teacher(self, grip_n, stationary=False):
        if self.action == "organize_refrigerator":
            yield from super().teacher(grip_n, stationary)
        else:
            from .handle import HandleStation

            yield from HandleStation.teacher(self, grip_n, stationary)

    def score(self, data):
        from roboassets.solids import body_frame

        from .outcomes import _clear, _first

        rotation = data["rotation"][:, 0]
        inverse = np.linalg.inv(body_frame(self.asset)[0])
        pos = data["position"][:, 0] + rotation @ inverse[:3, 3]
        distance = np.linalg.norm(pos - self.landing, axis=1)
        held = (data["jaw_n"][:, 0] > 0.15).all(axis=1)
        released = (data["jaw_n"][:, 0] < 0.1).all(axis=1)
        supported = data["support_n"][:, 0] > 0.1
        upright = (rotation @ inverse[:3, 2])[:, 2] > 0.98
        seated = (
            (distance < 0.020)
            & supported
            & released
            & upright
            & (np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.01)
        )
        ticks = []
        for label, mask in (
            ("lift", held & ~supported & (pos[:, 2] - pos[0, 2] > 0.022)),
            (
                "carry",
                held & ~supported & (np.linalg.norm(pos[:, :2] - self.landing[:2], axis=1) < 0.022),
            ),
            ("place", seated),
        ):
            hit = _first(mask, after=ticks[-1] + 1 if ticks else 0)
            if hit is None:
                return dict(
                    passed=False,
                    failure="no_" + label,
                    events=ticks,
                    placement_error_m=float(distance[-1]),
                )
            ticks.append(hit)
        error = None
        if (
            not held[ticks[0] : ticks[1] + 1].all()
            or (rotation @ inverse[:3, 2])[:, 2].min() < 0.95
        ):
            error = "lost_grasp"
        elif not seated[-100:].all():
            error = "unstable"
        elif data["contact_n"].max() > 0.1:
            error = "incidental_contact"
        elif not _clear(self, data):
            error = "scenery_overlap"
        return dict(
            passed=error is None,
            failure=error,
            step_ticks=ticks,
            placement_error_m=float(distance[-1]),
        )
