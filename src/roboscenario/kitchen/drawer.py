"""Open or close a prismatic kitchen drawer with the parked Mobile Panda."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra

from .handle import STEP, HandleStation, pad_reach, solve_path
from .layout import _fits

APPROACH = 0.12


def _park(places, seed, target):
    robot = next(p for p in places if p.name == "mobile_panda")
    banks = [p for p in places if p.asset.name == "drawers"]
    rng = Random(seed)
    rng.shuffle(banks)
    for bank in banks:
        levels = sorted(bank.asset.joints, key=lambda j: j.handle[2], reverse=True)
        joint = levels[{"top_drawer": 0, "middle_drawer": 1}[target.key]]
        handle = (bank.root @ [*joint.handle, 1])[:3]
        for lateral in (rng.uniform(-0.23, -0.19), -0.18, -0.24):
            distance = rng.uniform(0.59, 0.62)
            yaw = (bank.yaw + pi) % (2 * pi)
            base = replace(robot, yaw=yaw)
            center = handle - base.root[:3, :3] @ [lateral, -distance, handle[2]]
            base = replace(base, center=tuple(center))
            if _fits(base, places):
                return base, bank, joint, handle
    raise ValueError("No clear approach to a drawer bank")


def _path(arm, handle, *, raised_rim=False):
    """Solve along the slide axis with vertical jaws and a horizontal wrist."""
    x, y, z = (np.linalg.inv(arm.base.root) @ [*handle, 1])[:3]
    torso = 0.015 if z < 0.6 else 0.16
    if raised_rim:
        torso = z - 0.55
    pose = dict(torso=torso, finger_joint1=-0.011, finger_joint2=0.011)
    angles = np.array([-1.3, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25])

    if raised_rim or z < 0.6:
        angles = np.array([-1.06, 2.35, 0.29, 0.65, 2.13, 0.18, -1.83])

    reach = pad_reach(arm)
    goals = [
        np.array([[0.0, 1.0, 0.0, x], [0.0, 0.0, 1.0, y + reach + offset], [1.0, 0.0, 0.0, z]])
        for offset in np.arange(31) * STEP
    ]
    return solve_path(arm, pose, angles, goals)


class DrawerStation(HandleStation):
    def __init__(self, seed, room, target, design, *, cooking=True, closing=False):
        self.seed, self.room, self.design = seed, room, design
        places = ra.kitchen(**design["recipe"]).places
        if cooking:
            places = ra.cooking_setup(places)
        base, bank, joint, self.handle = _park(places, seed, target)
        self.closing = closing
        self.opening = Random(f"close/{seed}").uniform(0.13, 0.215) if closing else 0.0
        self.component = bank, joint
        axis = bank.root[:3, :3] @ joint.axis
        offset = axis * self.opening
        self.initial_handle = self.handle + offset
        # Move the loose contents with their carrier only at reset. The
        # simulator integrates their rigid body motion throughout the push.
        prefix = f"{bank.name}__{joint.name}_bottom__"
        layout = {p.name: p for p in places}
        layout[base.name] = base
        contents = []
        for p in places:
            if p.name.startswith(prefix):
                # Omit fixed decorations from the moving drawer.
                if not p.asset.movable:
                    del layout[p.name]
                    continue
                if closing:
                    p = replace(p, center=tuple(p.center + offset))
                    layout[p.name] = p
                contents.append(p)
        self.places = tuple(layout.values())
        self.support = bank.name
        self.item = f"{bank.name}.{joint.name}"
        self.items = (self.item,)
        verb = "Close" if closing else "Open"
        self.instruction = (
            f"{verb} the {target.label.lower()} in front of you, then let go of the handle."
        )
        self._mount(base)
        self.path = _path(self.arm, self.handle)
        self.approach = self.opening + 0.075 if closing else APPROACH
        self.start, _ = self._reference(self.approach, 0.0)
        self._connect(contents)
        goal = 0.0 if closing else Random(f"drawer/{seed}").uniform(0.185, 0.220)
        # Approach, grip, guide, settle, release and retreat.
        self.moves = [
            (self.opening, 225, False),
            (self.opening, 125, True),
            (goal, 450, True),
            (goal, 50, True),
            (goal, 100, False),
            (goal + 0.075, 175, False),
        ]
        self.steps = sum(n for _, n, _ in self.moves)
