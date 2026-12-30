"""Carry a demitasse from the counter into a wall cabinet, then shut the door."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT
from .drive import StraightDrive
from .handle import HandleStation, pad_reach, solve_path
from .layout import NoWorktopError, _fits
from .transfers import _park, _point


def _bay(places):
    # Use a 24-inch left-hinged unit with the counter directly below.
    for unit in places.values():
        if unit.asset.name != "wall_cabinet":
            continue
        joint = unit.asset.joints[0]
        if (
            joint.axis[2] != -1
            or abs(unit.asset.bounds[1, 0] - 0.3048) > 0.001
            or abs(unit.center[2] - 1.2956) > 0.001
        ):
            continue
        for counter in places.values():
            if counter.asset.name not in {"cabinet", "drawers"} or counter.bounds[1, 2] > 0.92:
                continue
            offset = unit.root[:3, :3].T @ (np.array(counter.center) - unit.center)
            if abs(offset[0]) > 0.01 or abs(offset[1] + 0.102) > 0.01:
                continue
            try:
                base = _park(places, unit, (0.05, -0.92))
            except NoWorktopError:
                continue
            if _fits(base, places.values(), (-0.43, 0)):
                return base, unit, counter, joint
    raise NoWorktopError("No clear approach to a wall cabinet and its counter")


class UpperStorage(HandleStation):
    sample_spacing = 1.0
    opening = approach = 0.0
    closing = False
    grip_n = 5.0
    destination = "upper_cabinet"
    instruction = "Open the upper cabinet, pick up the cup from the counter, lift it to the bottom shelf, place it inside and close the door."

    def __init__(self, seed, room, target, design, *, retrieve=False):
        self.retrieve = retrieve
        self.fixture = self.destination
        if retrieve:
            self.destination = "counter"
            self.instruction = "Open the upper cabinet, take the cup off the bottom shelf, set it on the counter and close the cabinet."
        self.seed, self.room, self.design = seed, room, design
        places = {p.name: p for p in ra.cooking_setup(ra.kitchen(**design["recipe"]).places)}
        base, unit, counter, joint = _bay(places)
        self.support, self.pickup_support = unit.name, counter.name
        self.component = unit, joint
        self.receiver = self.pad = unit
        self.initial_handle = _point(unit, joint.handle)
        self.item = unit.name + "." + joint.name
        self.bodies = (target.asset,)
        self.items = (self.item, target.asset)
        pickup, landing = (
            ((0.15, -0.345), (0.11, -0.077)),
            ((0.13, -0.346), (0.203, -0.083)),
            ((0.215, -0.36), (0.135, -0.065)),
        )[seed % 3]
        shelf = next(b for b in unit.asset.parts if b.name == "base")
        self.landing = _point(unit, (*landing, shelf.center[2] + shelf.half[2]))
        point = _point(unit, (*pickup, counter.bounds[1, 2] - unit.center[2]))
        self.cup = ra.Place(
            target.asset, ra.load(target.asset, fidelity="L1"), tuple(point), base.yaw
        )
        # Sight past the elbow during the final door pull. The cup nearest
        # the approach edge or far side of the shelf needs a wider offset.
        eye = (-0.26, -0.13, 0.82)
        if retrieve:
            eye = (
                (-0.45, -0.18, 0.66)
                if pickup[0] > 0.20 or landing[0] > 0.18
                else (-0.42, -0.19, 0.60)
            )
        sensors = tuple(
            replace(m, eye_m=eye, target_m=(0.0, -0.71, 0.28), fovy_deg=75)
            if m.name == "onboard"
            else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        places[base.name] = base
        for name, p in list(places.items()):
            local = unit.root[:3, :3].T @ (np.array(p.center) - unit.center)
            if name == target.asset or (
                p.asset.movable
                and abs(local[0]) < 0.30
                and -0.41 < local[1] < 0.18
                and -0.4 < local[2] < 0.3
            ):
                del places[name]
        self._mount(base)
        self.drive = StraightDrive(self.arm)
        self._route(base, unit, joint)
        if retrieve:
            self.pickup_support = unit.name
            self.cup = replace(self.cup, center=tuple(self.landing))
            self.landing = np.array(point)
        self.places = (*places.values(), self.cup)
        session = self.drive.arm.connect(
            [base, unit, counter, self.cup],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _route(self, base, unit, joint):
        inv = np.linalg.inv(base.root)
        root = inv @ unit.root
        reach = pad_reach(self.arm)

        def handle(theta, retract=0.0):
            mat = root @ joint.transform(np.deg2rad(theta))
            rotation = mat[:3, :3] @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
            return np.column_stack(
                (rotation, (mat @ [*joint.handle, 1])[:3] + rotation[:, 2] * (reach + retract))
            )

        arc = (
            [handle(0, d) for d in np.linspace(0.08, 0, 9)[:-1]]
            + [handle(t) for t in np.linspace(0, 72, 41)]
            + [handle(72, d) for d in np.linspace(0.01, 0.08, 8)]
        )
        door = solve_path(
            self.arm,
            dict(torso=0.34),
            np.array([1.08617, -0.39223, -1.25904, 0.15856, -2.62231, 1.36475, -1.59392]),
            arc,
        )

        # Pinch the cup around its body with the wrist parallel to the shelf.
        def side(point):
            pos = (inv @ [*point, 1])[:3] + [0, reach - 0.007, 0.034]
            return np.column_stack((np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]]), pos))

        first = side(self.cup.center)
        land = side(self.landing)
        # Seat the foot against the shelf before releasing the loaded fingers.
        if self.retrieve:
            first[2, 3] -= 0.0018
        else:
            land[2, 3] -= 0.0018
        pre = first.copy()
        pre[1, 3] += 0.10
        up = first.copy()
        up[2, 3] = land[2, 3] + 0.04
        inside = land.copy()
        inside[2, 3] += 0.04
        back = land.copy()
        back[1, 3] = up[1, 3]
        if self.retrieve:
            milestones = [pre, back, land, inside, up, first, pre]
        else:
            milestones = [pre, first, up, inside, land, back, pre]
        goals = [pre]
        for start, end in zip(milestones, milestones[1:]):
            goals.extend(np.linspace(start, end, 25)[1:])
        cup = solve_path(
            self.arm,
            dict(torso=0.18),
            np.array([-0.40966, 1.38317, -0.07219, -0.45617, 2.65548, -0.25609, -3.22912]),
            goals,
        )
        # Back out before changing torso height or the elbow will sweep
        # through the open door. Return along the same path after release.
        turn = np.vstack((door[-1], cup[0]))
        turn[:, :2] = -0.43 / self.drive.radius
        self.path = np.vstack((door, turn, cup, turn[::-1], door[::-1]))
        self.start = door[0]
        a = len(door) + 2
        b = a + len(cup) + 2
        self.moves = [
            (8, 225, False),
            (8, 125, True),
            (48, 1200, True),
            (48, 75, True),
            (48, 100, False),
            (56, 200, False),
            (a - 2, 650, False),
            (a - 1, 1100, False),
            (a, 650, False),
            (a + 24, 350, False),
            (a + 24, 125, True),
            (a + 48, 775, True),
            (a + 72, 525, True),
            (a + 96, 300, True),
            (a + 96, 125, False),
            (a + 120, 450, False),
            (a + 144, 675, False),
            (b - 2, 650, False),
            (b - 1, 1100, False),
            (b, 650, False),
            (b + 8, 200, False),
            (b + 8, 125, True),
            (b + 48, 1200, True),
            (b + 48, 100, True),
            (b + 48, 125, False),
            (b + 56, 225, False),
        ]
        if self.retrieve:
            self.moves[9:17] = [
                (a + 24, 675, False),
                (a + 48, 450, False),
                (a + 48, 125, True),
                (a + 72, 300, True),
                (a + 96, 525, True),
                (a + 120, 825, True),
                (a + 120, 125, False),
                (a + 144, 350, False),
            ]
        self.steps = sum(n for _, n, _ in self.moves)

    def score(self, data):
        from .stock import score_storage

        return score_storage(self, data, self.cup, retrieve=self.retrieve)
