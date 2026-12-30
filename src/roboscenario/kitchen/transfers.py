"""Transport free objects between supported kitchen surfaces with a parked arm."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra

from ..tasks import TRANSFERS, sink_mug
from . import DT
from .handle import HandleStation, solve_path
from .layout import NoWorktopError, _fits, worktop
from .placement import landing


def _point(place, xyz):
    return (place.root @ [*xyz, 1])[:3]


def _frozen(asset, positions):
    """Fix open drawers and doors at reset, keeping the same geometry for contact and images."""
    transforms = {j.name: j.transform(positions.get(j.name, 0)) for j in asset.joints}
    parts = []
    for part in asset.parts:
        if part.link in transforms:
            mat = transforms[part.link]
            size = part.size
            if len(size) == 3:
                size = tuple(abs(mat[:3, :3]) @ size)
            part = replace(
                part, center=tuple((mat @ [*part.center, 1])[:3]), size=size, link="fixed", mass=0.0
            )
        parts.append(part)
    return ra.Asset(asset.name, parts)


def _park(places, fixture, xy, yaw=0):
    base = replace(
        places["mobile_panda"],
        center=tuple(_point(fixture, (*xy, -fixture.center[2]))),
        yaw=(fixture.yaw + pi + yaw) % (2 * pi),
    )
    if not _fits(base, places.values()):
        raise NoWorktopError("No clear approach to this work surface")
    places[base.name] = base
    return base


class TransferPlan(HandleStation):
    component = drive = None
    torso_locked = True
    sample_spacing = 1.0
    approach = 0.0

    def __init__(self, seed, room, target, design, action, *, articulated=False):
        self.articulated = articulated
        self.seed, self.room, self.design = seed, room, design
        self.item, self.destination = target.asset, target.destination
        if self.destination == "sink":
            self.item = sink_mug(seed)
        self.items = self.bodies = (self.item,)
        self.instruction = TRANSFERS[action][3] + "."
        self.rng = Random(f"{action}/{seed}")
        self.side = 1 if seed % 2 else -1
        self.grip_n = 5.0
        self.height = 0.13
        self.torso = 0.17
        self.offset = np.zeros(3)
        self.freezer = self.item in ("freezer_pot", "sorbet_tub")
        if self.freezer:
            from .freezer import tub

            self.asset = tub(self.item, seed)
        else:
            from .ingredients import load

            self.asset = load(design, self.item)
        if self.destination == "bowl":
            layout = worktop(design, seed, self.items)
        else:
            layout = ra.kitchen(**design["recipe"]).places
        places = {
            p.name: p for p in ra.cooking_setup(layout) if p.name not in {self.item, target.asset}
        }
        support, point = getattr(self, "_" + self.destination)(places)
        base = places["mobile_panda"]
        # A fixed head orientation must cover the pickup and the lower landing
        # surface, including transfers made out to either side of the chassis.
        if self.destination in {"drawer", "dishwasher_rack", "refrigerator_shelf"}:
            plate = next(p for p in base.asset.parts if p.name == "mount_plate")
            midpoint = (np.asarray(point) + self.landing) / 2
            target = base.root[:3, :3].T @ (midpoint - base.center) - plate.center
            target[2] += self.offset[2] + self.height / 2 - self.torso
            # Sight along the counter side of the arm so the approach does
            # not hide the bottle behind the elbow at the start of the run.
            head = {}
            if self.destination == "refrigerator_shelf":
                head["eye_m"] = (-0.26 * self.side, -0.13, 0.75)
            fovy = 58
            if self.articulated and (
                self.receiver.name == "refrigerator_bottom_freezer"
                or self.freezer
                and self.seed % 3 == 2
            ):
                # Keep the open door in view as the bottle clears the far counter.
                target[0] += 0.12
                fovy = 60
            sensors = tuple(
                replace(m, target_m=tuple(target), fovy_deg=fovy, **head)
                if m.name == "onboard"
                else m
                for m in base.asset.sensors
            )
            base = replace(base, asset=replace(base.asset, sensors=sensors))
            places[base.name] = base
        self.support = support.name
        self._mount(base)
        item = ra.Place(self.item, self.asset, tuple(point), base.yaw)
        self.places = (*places.values(), item)
        self._route(point, base)
        self.steps = sum(n for _, n, _ in self.moves)
        self.contacts = base, support, item

    def _bowl(self, places):
        mug = places.pop("cortado_mug")
        base = places["mobile_panda"]
        x = self.side * self.rng.uniform(0.14, 0.177)
        point = mug.center + base.root[:3, 0] * (x + 0.16)
        self.receiver, self.pad, self.floor = landing("bowl", mug, base, x)
        places[self.receiver.name] = self.receiver
        self.landing = self.receiver.center
        if record := self.design.get("ingredients", {}).get(self.item):
            from .ingredients import pinch_force

            self.offset[2] = record["grip_height_mm"] / 1000
            self.grip_n = pinch_force(record)
        else:
            self.offset[2] = 0.02106
        return next(
            p
            for p in places.values()
            if p.asset.name == "cabinet"
            and np.all(p.bounds[0, :2] < point[:2])
            and np.all(p.bounds[1, :2] > point[:2])
        ), point

    def _sink(self, places):
        sink = places["sink"]
        places.pop("wash_sink_0", None)
        places.pop("wash_sink_1", None)
        self.receiver = self.pad = sink
        self.floor = 0.0
        self.torso = 0.115
        self.height = 0.119
        side = self.side
        if self.item == "porcelain_demitasse":
            # Reach forward across the basin from the narrow front ledge.
            start = (side * 0.095, -0.255)
            goal = (-side * 0.185, -0.052)
            park = (0, -0.655)
            self.offset[2] = 0.036
        elif self.item == "stoneware_diner_mug":
            # Carry a compact stoneware mug across the entire basin.
            from .loading import open_hinge, scaled

            # Turn the swivel spout out of the wrist camera's path at reset.
            sink = open_hinge(places, sink, "spout", "sink_spout")
            places[sink.name] = self.receiver = self.pad = sink
            self.asset = scaled(self.asset, 0.74)
            start = (side * 0.34, -0.176)
            goal = (-side * 0.181, -0.047)
            park = (side * 0.13, -0.625)
            self.offset[2] = 0.055
        else:
            y = self.rng.uniform(-0.145, -0.068)
            start = (side * 0.34, y)
            goal = (side * self.rng.uniform(0.115, 0.165), y + 0.046)
            park = (side * 0.215, y - 0.51)
            self.offset[2] = 0.053
        _park(places, sink, park)
        self.landing = _point(sink, (*goal, 0.6944))
        return sink, _point(sink, (*start, 0.90))

    def _drawer(self, places):
        banks = [p for p in places.values() if p.asset.name == "drawers"]
        self.rng.shuffle(banks)
        bank = banks[0]
        joint = max(bank.asset.joints, key=lambda j: j.handle[2])
        opened = joint.travel
        bank = replace(bank, asset=_frozen(bank.asset, {joint.name: opened}))
        places[bank.name] = bank
        for name, p in list(places.items()):
            local = bank.root[:3, :3].T @ (np.array(p.center) - bank.center)
            if name.startswith(f"{bank.name}__{joint.name}_bottom__") or (
                p.asset.movable
                and abs(local[0]) < bank.asset.bounds[1, 0]
                and abs(local[1]) < 0.305
                and 0.91 < local[2] < 1.22
            ):
                del places[name]
        _park(places, bank, (self.side * 0.565, -0.742))
        bottom = next(b for b in bank.asset.parts if b.name == joint.name + "_bottom")
        self.receiver = self.pad = bank
        self.floor = 0.0
        self.landing = _point(bank, (self.side * 0.024, -0.504, bottom.center[2] + bottom.half[2]))
        self.offset[:] = [0, -0.032, 0.018]
        self.torso = 0.107
        self.height = 0.145
        return bank, _point(bank, (self.side * 0.221, -0.19, 0.9144))

    def _dishwasher_rack(self, places):
        from .loading import dishwasher

        return dishwasher(self, places)

    def _refrigerator_shelf(self, places):
        from .loading import refrigerator

        return refrigerator(self, places, articulated=self.articulated)

    def _route(self, point, base, bend=0.0):
        self._carry(point, base, bend)
        self.locked = [
            self.model.joint_names.index(n) for n in ("left_wheel", "right_wheel", "torso")
        ]
        limits = self.model.limits.copy()
        limits[self.locked] = self.start[self.locked, None]
        self.model = replace(self.model, limits=limits)
        self.arm = replace(self.arm, physics=self.model)

    def _carry(self, point, base, bend, *, release_offset_y=0.0):
        self.start = self.arm.coordinates("carry")
        self.start[self.jaws] = 0
        self.start[self.model.joint_names.index("torso")] = self.torso
        pose = dict(zip(self.model.joint_names, self.start, strict=True))
        wrist = self.arm.rig.site_frames(pose)["wrist"][:3]
        tip = self.arm.rig.interaction_points(pose)["left_contact"]
        shift = self.offset + [0, 0, wrist[2, 3] - tip[2]]
        pick = (np.linalg.inv(base.root) @ [*point, 1])[:3] + shift
        drop = (np.linalg.inv(base.root) @ [*self.landing, 1])[:3] + shift
        drop[2] += self.floor + 0.001
        first, second = pick.copy(), drop.copy()
        first[2] = second[2] = max(pick[2], drop[2]) + self.height
        # The offset is in the base frame. Apply it only during descent,
        # keeping the approach above the original landing point.
        drop[1] += release_offset_y
        goals = [wrist]
        self.moves = []
        carry = [(second, 400, True)]
        if getattr(self, "operation", None) is not None:
            # Intermediate goals specify workpiece roots in world coordinates.
            inv = np.linalg.inv(base.root)
            carry = [
                ((inv @ [*root, 1])[:3] + shift, duration, True)
                for root, duration in self.operation.route()
            ]
            carry.append((second, 300, True))
        if self.destination == "refrigerator_shelf":
            out, across = first.copy(), second.copy()
            out[1] = across[1] = -0.32
            carry = [(out, 350, True), (across, 525, True), (second, 400, True)]
        for pos, time, grasp in [
            (first, 225, False),
            (pick, 300, False),
            (pick, 75, True),
            (first, 300, True),
            *carry,
            (second, 50, True),
            (drop, 625, True),
            (drop, 100, False),
            (second, 350, False),
            (second, 75, False),
        ]:
            end = wrist.copy()
            end[:, 3] = pos
            if not np.array_equal(end, goals[-1]):
                segment = np.linspace(goals[-1], end, 25)[1:]
                if pos is second and grasp and bend:
                    # Bow the carry across the counter with zero lateral speed
                    # where it meets the two vertical strokes.
                    u = np.arange(1, 25) / 24
                    segment[:, 1, 3] += bend * (4 * u * (1 - u)) ** 2
                goals.extend(segment)
            # A zero-duration point is an interior knot of one continuous
            # pass (e.g. stirring). Keep its IK samples without stopping.
            if time:
                self.moves.append((len(goals) - 1, time, grasp))
        self.path = solve_path(
            self.arm,
            {"torso": self.torso},
            np.array([pose[f"joint{i}"] for i in range(1, 8)]),
            goals,
        )

    def teacher(self, grip_n, stationary=False):
        for effort in super().teacher(grip_n, stationary):
            state = self.world.observe()
            offset = state["arm.q"][self.jaws].mean()
            speed = state["arm.v"][self.jaws].mean()
            correction = np.clip(850 * offset + 15 * speed, -grip_n, grip_n)
            limit = self.model.effort[self.jaws]
            effort[self.jaws] = np.clip(effort[self.jaws] - correction, -limit, limit)
            effort[self.locked] = 0
            yield effort


class TransferStation(TransferPlan):
    def __init__(self, seed, room, target, design, action):
        super().__init__(seed, room, target, design, action)
        base, support, item = self.contacts
        contacts = [base, support, item]
        if self.pad.name != support.name:
            contacts.append(self.pad)
        session = self.arm.connect(
            contacts,
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def plan_grasp(self, point, dz, rise, bend):
        self.offset = self.offset + [0, 0, dz]
        self.height += rise
        self._route(point, self.arm.base, bend)

    def check_transfer(self, data, held, roots, lifted, carried):
        if np.any(data["effort"][:, self.locked]) or not np.allclose(
            data["q"][:, self.locked], self.start[self.locked], rtol=0, atol=1e-7
        ):
            return "base_or_torso_moved"
        if not held[lifted:carried].all():
            return "lost_before_destination"
        loss = carried + np.flatnonzero((data["jaw_n"][carried:, 0] <= 0.2).any(axis=1))[0]
        if abs(roots[loss, 2] - self.landing[2] - self.floor) > 0.006:
            return "dropped_object"
        q = np.clip(data["q"][-1], *self.model.limits.T)
        tips = self.arm.points(dict(zip(self.model.joint_names, q, strict=True)))
        if (
            min(tips[k + "_contact"][2] for k in ("left", "right"))
            < roots[-1, 2] + self.offset[2] + 0.075
        ):
            return "not_withdrawn"
        return None
