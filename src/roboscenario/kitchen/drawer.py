"""Open a real prismatic kitchen drawer with the parked Mobile Panda."""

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


def _park(places, seed):
    robot = next(p for p in places if p.name == "mobile_panda")
    banks = [p for p in places if p.asset.name == "drawers"]
    rng = Random(seed)
    rng.shuffle(banks)
    for bank in banks:
        joint = max(bank.asset.joints, key=lambda j: j.handle[2])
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
    pose = dict(torso=0.16, finger_joint1=-0.011, finger_joint2=0.011)
    angles = np.array([-1.3, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25])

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

    def __init__(self, seed, room, target, design, *, cooking=True):
        self.seed, self.room, self.design = seed, room, design
        places = ra.kitchen(**design["recipe"]).places
        if cooking:
            places = ra.cooking_setup(places)
        base, bank, joint, self.handle = _park(places, seed)
        self.places = tuple(base if p.name == base.name else p for p in places)
        self.component = bank, joint
        self.support = bank.name
        self.item = f"{bank.name}.{joint.name}"
        self.items = (self.item,)
        self.instruction = "Open the top drawer in front of you, then let go of the handle."
        self.arm = mount_tree(
            base, replace(ra.robots.load_robot("mobile_panda"), asset=base.asset), parked=True
        )
        self.model = self.arm.physics
        self.jaws = [self.model.joint_names.index(k) for k in ("finger_joint1", "finger_joint2")]
        self.path = _path(self.arm, self.handle)
        self.start = self.path[round(APPROACH / STEP)]
        contents = [p for p in places if p.name.startswith(f"{bank.name}__{joint.name}_bottom__")]
        self.bodies = tuple(p.name for p in contents)
        session = self.arm.connect(
            [base, bank, *contents],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()
        pull = Random(f"drawer/{seed}").uniform(0.185, 0.220)
        # Approach, close, pull, settle, release and retreat.
        self.moves = [
            (0.0, 225, False),
            (0.0, 125, True),
            (pull, 450, True),
            (pull, 50, True),
            (pull, 100, False),
            (pull + 0.075, 175, False),
        ]
        self.steps = sum(n for _, n, _ in self.moves)

    def teacher(self, grip_n, stationary=False):
        start = APPROACH
        for end, n, grasp in [(start, self.steps, False)] if stationary else self.moves:
            for i in range(1, n + 1):
                u = i / n
                s = (start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))) / STEP
                ds = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT)) / STEP
                k = max(0, min(int(s), len(self.path) - 2))
                delta = self.path[k + 1] - self.path[k]
                ref = self.path[k] + (s - k) * delta
                yield track(self, ref, ds * delta, grip_n if grasp else None)
            start = end
