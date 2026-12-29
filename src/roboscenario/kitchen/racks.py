"""Manipulate an appliance rack on its rails with the door already down."""

from dataclasses import replace
from math import pi
from random import Random

import roboassets as ra
from roboassets.model import Joint

from .drawer import _path
from .handle import HandleStation
from .layout import _fits


def rack_asset(asset):
    oven = asset.name == "oven"
    key = "shelf" if oven else "rack"
    if oven:
        # Pinch the existing plate 11 mm behind its leading face.
        tray = next(p for p in asset.parts if p.name == "tray_1")
        edge = (-0.215, tray.center[1] - tray.half[1] + 0.011, tray.center[2])
    else:
        # The gripper straddles the upper rim between the second and third wires.
        rim = next(p for p in asset.parts if p.name == "rim_1_0")
        wires = sorted(p.center[0] for p in asset.parts if p.name.startswith("wire_1_0_"))
        edge = ((wires[1] + wires[2]) / 2, *rim.center[1:])
    slide = Joint(key, (0, -1, 0), 0.32, edge, damping=9, resistance=0.9)
    hinge = next(j for j in asset.joints if j.name == "door")
    mat = hinge.transform(pi / 2)
    parts = []
    for p in asset.parts:
        if p.link == "door":
            # Freeze the fully open panel in the physical scene as well as the replay.
            size = tuple((abs(mat[:3, :3]) @ p.size).round(8))
            p = replace(
                p, link="fixed", mass=0.0, size=size, center=tuple((mat @ [*p.center, 1])[:3])
            )
        elif (
            p.name == "tray_1"
            or p.link == "upper_rack"
            or (
                not oven
                and p.name.startswith(("basket_1", "side_1_", "end_1_", "rim_1_", "wire_1_"))
            )
        ):
            # The original hidden front collision panel spans the gaps in
            # the wire grid. Give the visible wires and rim their own contacts.
            if p.name == "end_1_0":
                continue
            if p.name.startswith("wire_1_0_"):
                radius, height = p.size
                p = replace(
                    p,
                    size=(2 * radius, 2 * radius, height),
                    round_axis="z",
                    link=key,
                    mass=0.009,
                    collision=True,
                )
            elif p.name == "rim_1_0":
                p = replace(p, link=key, mass=0.055, collision=True)
            else:
                mass = 0.85 if p.name in ("tray_1", "basket_1") else 0.12
                p = replace(p, link=key, mass=mass if p.collision else 0.0)
        parts.append(p)
    return ra.Asset(
        asset.name,
        parts,
        (slide, *(j for j in asset.joints if j.name not in ("door", "upper_rack"))),
    )


class RackStation(HandleStation):
    def __init__(self, seed, room, target, design, *, cooking=True, closing=False):
        self.seed, self.room, self.design = seed, room, design
        places = ra.kitchen(**design["recipe"]).places
        if cooking:
            places = ra.cooking_setup(places)
        name = target.asset.removesuffix("_rack")
        old = next(p for p in places if p.asset.name == name)
        bank = replace(old, asset=rack_asset(old.asset))
        joint = bank.asset.joints[0]
        self.component = bank, joint
        self.grasp_surface = "tray_1" if name == "oven" else "rim_1_0"
        self.contact_half = (0.025, 0.023, 0.010) if name == "oven" else (0.017, 0.008, 0.008)
        self.support = bank.name
        self.item = f"{bank.name}.{joint.name}"
        self.items = (self.item,)
        self.closing = closing
        self.handle = (bank.root @ [*joint.handle, 1])[:3]
        robot = next(p for p in places if p.name == "mobile_panda")
        base = replace(robot, yaw=(bank.yaw + pi) % (2 * pi))
        center = self.handle - base.root[:3, :3] @ [
            -0.42 if name == "oven" else -0.37,
            -0.61,
            self.handle[2],
        ]
        base = replace(base, center=tuple(center))
        self.places = tuple(
            bank if p is old else base if p is robot else p
            for p in places
            if not p.name.startswith(bank.name + "__")
        )
        if not _fits(base, self.places):
            raise ValueError("Rack approach blocked")
        self._mount(base)
        self.path = _path(self.arm, self.handle, raised_rim=name == "dishwasher")
        span = Random(seed).uniform(0.185, 0.208)
        self.opening = span if closing else 0.0
        self.initial_handle = self.handle + bank.root[:3, :3] @ joint.axis * self.opening
        self.approach = self.opening + 0.075
        self.start, _ = self._reference(self.approach, 0.0)
        self._connect(())
        goal = 0.0 if closing else span
        self.grip_n = 6.0
        self.moves = [
            (self.opening, 150, False),
            (self.opening, 75, True),
            (goal, 375, True),
            (goal, 50, True),
            (goal, 75, False),
            (goal + 0.075, 150, False),
        ]
        self.steps = sum(n for _, n, _ in self.moves)
        self.instruction = (
            ("Push in" if closing else "Pull out") + " the " + target.label.lower() + "."
        )
