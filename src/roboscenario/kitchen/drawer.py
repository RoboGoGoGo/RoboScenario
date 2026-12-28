"""Open or close a prismatic kitchen drawer with the parked Mobile Panda."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra

from ..asset_arm import mount_tree
from . import DT
from .layout import _fits
from .station import track

STEP = 0.01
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


def _path(arm, handle):
    """Solve along the slide axis with vertical jaws and a horizontal wrist."""
    x, y, z = (np.linalg.inv(arm.base.root) @ [*handle, 1])[:3]
    joints = [f"joint{i}" for i in range(1, 8)]
    torso = 0.015 if z < 0.6 else 0.16
    pose = dict(torso=torso, finger_joint1=-0.011, finger_joint2=0.011)
    angles = np.array([-1.3, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25])

    if z < 0.6:
        angles = np.array([-1.06, 2.35, 0.29, 0.65, 2.13, 0.18, -1.83])

    def wrist(q):
        return arm.rig.site_frames(dict(pose, **dict(zip(joints, q, strict=True))))["wrist"][
            :3
        ].ravel()

    # Keep a pair of pad probes on the flat face of the narrow pull.
    rest = arm.rig.poses["carry"]
    contacts = arm.rig.interaction_points(rest)
    reach = arm.rig.site_frames(rest)["wrist"][2, 3] - contacts["left_contact"][2]
    goal = np.array([[0.0, 1.0, 0.0, x], [0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, z]])
    path = []
    for offset in np.arange(31) * STEP:
        goal[1, 3] = y + reach + 0.007 + offset
        for _ in range(14):
            start = wrist(angles)
            residual = goal.ravel() - start
            if np.linalg.norm(residual) < 1e-8:
                break
            jac = np.column_stack(
                [(wrist(angles + axis) - start) * 1e6 for axis in np.eye(7) * 1e-6]
            )
            angles += np.linalg.lstsq(jac, residual, rcond=1e-6)[0]
        else:
            raise ValueError("Drawer beyond working reach")
        path.append(arm.coordinates(dict(pose, **dict(zip(joints, angles, strict=True)))))
    return np.array(path)


class DrawerStation:
    destination = None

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
        self.arm = mount_tree(
            base, replace(ra.robots.load_robot("mobile_panda"), asset=base.asset), parked=True
        )
        self.model = self.arm.physics
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]
        self.path = _path(self.arm, self.handle)
        self.approach = self.opening + 0.075 if closing else APPROACH
        self.start, _ = self._reference(self.approach, 0.0)
        self.bodies = tuple(p.name for p in contents)
        session = self.arm.connect(
            [base, bank, *contents],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()
        if closing:
            self.initial["state"][self.world.key(self.item, "q")] = self.opening
            self.world.restore(self.initial)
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

    def _reference(self, distance, speed):
        s = distance / STEP
        k = max(0, min(int(s), len(self.path) - 2))
        delta = self.path[k + 1] - self.path[k]
        return self.path[k] + (s - k) * delta, (speed / STEP) * delta

    def teacher(self, grip_n, stationary=False):
        start = self.approach
        for end, n, grasp in [(start, self.steps, False)] if stationary else self.moves:
            for i in range(1, n + 1):
                u = i / n
                distance = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                speed = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                ref, rate = self._reference(distance, speed)
                yield track(self, ref, rate, grip_n if grasp else None)
            start = end
