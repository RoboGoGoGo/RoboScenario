"""Carry a ramekin into a countertop microwave with a low, angled wrist."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT, cabinet
from .drive import StraightDrive
from .handle import HandleStation, solve_path
from .layout import NoWorktopError, _fits
from .loading import _clear_pickup, scaled
from .microwave import _clear, microwave_bays
from .transfers import _frozen, _park, _point


def _opposite(unit):
    """Reflect the entire housing, controls, swing and pull for the other hinge."""

    def mirror(xyz):
        return (-xyz[0], *xyz[1:])

    parts = tuple(replace(p, center=mirror(p.center)) for p in unit.asset.parts)
    # Slide directions are vectors. Rotation axes are axial vectors, so
    # reflection reverses the sense of rotation as well.
    joints = tuple(
        replace(
            j,
            pivot=mirror(j.pivot) if j.pivot is not None else None,
            handle=mirror(j.handle),
            axis=tuple(-v for v in mirror(j.axis)) if j.pivot is not None else mirror(j.axis),
        )
        for j in unit.asset.joints
    )
    return replace(unit, asset=replace(unit.asset, parts=parts, joints=joints))


def _bay(places, pickup, reserved=None):
    # Opening an empty appliance only needs door clearance. For a loaded
    # transfer, check the ramekin support and retreat on both sides of
    # each candidate before moving on to the next counter.
    for offset in (False, True):
        for room, _, oven, _, _ in microwave_bays(places, wide=True, offset=offset):
            if bay := _transfer_bay(room, oven, pickup, reserved):
                return bay
    raise NoWorktopError("No clear microwave swing with an adjacent counter")


def _transfer_bay(room, oven, pickup, reserved):
    for side in (1, -1):
        unit = oven if side > 0 else _opposite(oven)
        point = _point(unit, (side * pickup[0], pickup[1], 0))
        if reserved is not None:
            # Clear the open jaws at pickup as well as the entire door arc.
            if np.linalg.norm(point - reserved.center) < 0.15 or not _clear(unit, (reserved,)):
                continue
        layout = {p.name: p for p in room if p.name not in {"microwave", "ramekin"}}
        if side < 0 and not _clear(unit, tuple(layout.values())):
            continue
        for counter in room:
            if counter.asset.name not in ("cabinet", "drawers", "dishwasher"):
                continue
            low, high = counter.bounds
            if (
                abs(high[2] - point[2]) > 1e-4
                or np.any(low[:2] > point[:2] - 0.035)
                or np.any(high[:2] < point[:2] + 0.035)
            ):
                continue
            layout[unit.name] = unit
            try:
                base = _park(layout, unit, (side * 0.155, -0.919))
            except NoWorktopError:
                continue
            if not _fits(base, layout.values(), (-0.36, 0)):
                continue
            _clear_pickup(layout, counter, point, (0.085, 0.10))
            return layout, base, unit, counter, side, point
    return None


class MicrowaveStorage(HandleStation):
    sample_spacing = 1.0
    opening = approach = 0.0
    closing = False
    grip_n = 5.0
    destination = "microwave"
    instruction = "Open the microwave, pick up the ramekin from the counter, carry it to the opening, set it inside and close the door."

    def __init__(self, seed, room, target, design, *, retrieve=False, rolling=False, reserved=None):
        self.retrieve = retrieve
        self.fixture = self.destination
        if retrieve:
            self.destination = "counter"
            self.instruction = "Open the microwave, take out the ramekin, place it on the adjacent counter and close the door."
        self.seed, self.room, self.design = seed, room, design
        pickup, land = (
            ((0.37, -0.126), (-0.01, -0.097)),
            ((0.429, -0.142), (-0.065, -0.086)),
            ((0.391, -0.078), (0.012, -0.08)),
        )[seed % 3]
        if rolling:
            # Leave wrist clearance at the upper trim for both passes
            # with a steering base, keeping the bowl on the turntable.
            land = (land[0], min(land[1], -0.097))
        kitchen = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        places, base, unit, counter, side, point = _bay(kitchen, pickup, reserved)
        self.support, self.pickup_support = unit.name, counter.name
        self.receiver = self.pad = unit
        joint = unit.asset.joints[0]
        self.component = unit, joint
        self.item = unit.name + ".door"
        self.bodies = (target.asset,)
        self.items = (self.item, *self.bodies)
        self.initial_handle = _point(unit, joint.handle)
        self.landing = _point(unit, (side * land[0], land[1], 0.054))
        self.bowl = ra.Place(
            target.asset, scaled(ra.load("ramekin", fidelity="L1"), 0.70), tuple(point), base.yaw
        )
        # Sight along the pickup side, clear of the elbow as the base backs out.
        eye = (-0.34, -0.28, 0.83) if side > 0 else (0.35, -0.30, 0.86)
        # The returning elbow can cover the door for a frame after unloading.
        if retrieve and side > 0:
            eye = (-0.35, -0.30, 0.86)
        # On a mirrored route this same rig also opens the refrigerator.
        # Set the raised camera behind the door swing and move the wrist
        # lens 10 mm toward the fingers to clear the folded forearm.
        if rolling and side < 0:
            eye = (0.35, 0.0, 0.86)
        sensors = tuple(
            replace(m, eye_m=eye, target_m=(0.0, -0.75, 0.14), fovy_deg=76)
            if m.name == "onboard"
            else m
            for m in base.asset.sensors
        )
        if rolling and side < 0:
            sensors = tuple(
                replace(m, eye_m=(*m.eye_m[:2], m.eye_m[2] - 0.010)) if m.name == "wrist" else m
                for m in sensors
            )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        places[base.name] = base
        self._mount(base)
        self.drive = StraightDrive(self.arm)
        try:
            self._plan(unit, base, side, pickup, land)
        except ValueError as exc:
            raise NoWorktopError("Microwave carry outside joint limits") from exc
        support = replace(counter, asset=_frozen(counter.asset, {}))
        if retrieve:
            self.pickup_support = unit.name
            self.bowl = replace(self.bowl, center=tuple(self.landing))
            self.landing = np.array(point)
        self.places = (*places.values(), self.bowl)
        session = self.drive.arm.connect(
            [base, unit, support, self.bowl],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
            fingertip=getattr(self, "press_keys", False),
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _plan(self, unit, base, side, pickup, land):
        template = unit if side > 0 else _opposite(unit)
        parking = replace(base, center=tuple(_point(unit, (0.155, -0.919, -unit.center[2]))))
        arm = replace(self.arm, base=parking)
        door = cabinet._path(arm, template, template.asset.joints[0], 1, np.deg2rad(82), 0.25)
        # A vertical wrist hits the top of the 227 mm opening. Pitch the
        # wrist and pinch the body 24 mm above the foot instead.
        t = np.deg2rad(20)
        c, s = np.cos(t), np.sin(t)

        def g(x, y, h):
            return np.array(
                [
                    [1, 0, 0, 0.155 - x],
                    [0, s, c, -0.919 - y + 0.0934 * c],
                    [0, -c, s, 0.9144 + h + 0.024 + 0.0934 * s],
                ]
            )

        steps = [
            g(pickup[0], pickup[1] - 0.088, 0),
            g(*pickup, 0),
            g(*pickup, 0.088),
            g(pickup[0], -0.298, 0.088),
            g(land[0], -0.298, 0.088),
            g(*land, 0.088),
            g(*land, 0.054),
            g(land[0], -0.298, 0.054),
        ]
        goals = [steps[0]] + [
            w for a, b in zip(steps, steps[1:]) for w in np.linspace(a, b, 13)[1:]
        ]
        path = solve_path(
            arm,
            dict(torso=0.01),
            np.array(
                [
                    1.53506882,
                    -0.49743310,
                    -1.82683868,
                    0.44030002,
                    -2.82312494,
                    1.34468841,
                    1.52934253,
                ]
            ),
            goals,
        )
        # Solve from the known counter branch of the IK, even on retrieval.
        if self.retrieve:
            path = path[::-1]
        # Turn the elbow in the aisle, away from the opened panel.
        t = np.vstack((door[-1], path[0], path[-1], door[-1]))
        t[:, :2] = -0.36 / self.drive.radius
        self.path = np.vstack((door, t[:2], path, t[2:], door[::-1]))
        if side < 0:
            self.path[:, 3:10:2] *= -1
        self.start = self.path[0]
        self.carry_index = len(door) + 2
        self.moves = self._moves(self.retrieve)
        self.steps = sum(n for _, n, _ in self.moves)

    def _moves(self, retrieve):
        a = self.carry_index
        b = len(self.path) - (a - 2)
        moves = [
            (8, 225, False),
            (8, 125, True),
            (48, 1000, True),
            (48, 75, True),
            (48, 100, False),
            (56, 175, False),
            (a - 2, 600, False),
            (a - 1, 1350, False),
            (a, 600, False),
            (a + 12, 250, False),
            (a + 12, 100, True),
            (a + 24, 250, True),
            (a + 36, 375, True),
            (a + 48, 600, True),
            (a + 60, 400, True),
            (a + 72, 200, True),
            (a + 72, 125, False),
            (a + 84, 400, False),
            (b - 2, 600, False),
            (b - 1, 1350, False),
            (b, 600, False),
            (b + 8, 175, False),
            (b + 8, 125, True),
            (b + 48, 1000, True),
            (b + 48, 75, True),
            (b + 48, 100, False),
            (b + 56, 175, False),
        ]
        if retrieve:
            moves[9:18] = [
                (a + 12, 400, False),
                (a + 12, 125, True),
                (a + 24, 225, True),
                (a + 36, 400, True),
                (a + 48, 600, True),
                (a + 60, 375, True),
                (a + 72, 275, True),
                (a + 72, 125, False),
                (a + 84, 250, False),
            ]
        return moves

    def score(self, data):
        from .stock import score_storage

        return score_storage(self, data, self.bowl, retrieve=self.retrieve)
