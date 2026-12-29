"""Follow the pull of a side-hinged or drop-down kitchen door."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra

from ..tasks import COLD_STORAGE
from .handle import STEP, HandleStation, pad_reach, solve_path
from .layout import _fits


def _park(places, seed, side):
    robot = next(p for p in places if p.name == "mobile_panda")
    rng = Random(seed)
    cabinets = [
        p for p in places if p.asset.name == "cabinet" and p.asset.joints[0].axis[2] == -side
    ]
    rng.shuffle(cabinets)
    for bank in cabinets:
        joint = bank.asset.joints[0]
        handle = (bank.root @ [*joint.handle, 1])[:3]
        for lateral in (rng.uniform(0.2, 0.24), 0.18, 0.26):
            distance = rng.uniform(0.60, 0.63)
            base = replace(robot, yaw=(bank.yaw + pi) % (2 * pi))
            center = handle - base.root[:3, :3] @ [lateral * side, -distance, handle[2]]
            base = replace(base, center=tuple(center))
            if _fits(base, places):
                return base, bank, joint, handle
    raise ValueError("No clear approach to this cabinet hinge side")


def _park_cold_storage(places, compartment):
    from roboassets import refrigerators

    # Use the wide bay only. Stock on the old French doors and lower bin
    # belongs to a different shelf layout and cannot move with this unit.
    old = next((p for p in places if p.asset.name == "refrigerator_french_door"), None)
    if old is None:
        raise ValueError("No full-width refrigerator bay")
    unit = refrigerators.build(COLD_STORAGE)
    bank = replace(old, name=unit.name, asset=unit)
    places = tuple(
        bank if p is old else p for p in places if not p.name.startswith(old.name + "__")
    )
    # RoboAssets puts the freezer on the left of the center mullion.
    leaf = "door" if compartment == "freezer" else "door_right"
    joint = next(j for j in unit.joints if j.name == leaf)
    side = -joint.axis[2]
    handle = (bank.root @ [*joint.handle, 1])[:3]
    robot = next(p for p in places if p.name == "mobile_panda")
    base = replace(robot, yaw=(bank.yaw + pi) % (2 * pi))
    center = handle - base.root[:3, :3] @ [0.05 * side, -0.65, handle[2]]
    base = replace(base, center=tuple(center))
    if not _fits(base, places):
        raise ValueError("No clear approach to the refrigerator")
    return places, base, bank, joint, handle


def _park_appliance(places, name, seed, closing):
    from roboassets.dynamics import Spring

    bank = next((p for p in places if p.asset.name == name), None)
    if bank is None:
        raise ValueError(f"This kitchen has no {name}")
    # The two appliances share a hinged panel. A torsion spring with a small
    # closing preload balances its weight through the working arc.
    asset = bank.asset
    joint = next(j for j in asset.joints if j.name == "door")
    # A damped, gravity-assisted hinge for opening. The original closing
    # fixture uses a stronger counterbalance to hold the reset angle.
    if closing:
        balanced = replace(joint, spring=Spring(14.2, rest=-0.016))
    else:
        balanced = replace(joint, spring=Spring(9.4, rest=-0.03), damping=4.0)
    joints = tuple(balanced if j == joint else j for j in asset.joints)
    bank = replace(bank, asset=replace(asset, joints=joints))
    places = tuple(bank if p.name == bank.name else p for p in places)
    handle = (bank.root @ [*joint.handle, 1])[:3]
    robot = next(p for p in places if p.name == "mobile_panda")
    base = replace(robot, yaw=(bank.yaw + pi) % (2 * pi))
    rng = Random(f"{name}/{seed}")
    positions = (
        (
            (rng.uniform(-0.32, -0.28), rng.uniform(0.65, 0.68)),
            (-0.30, 0.66),
            (-0.27, 0.64),
            (-0.34, 0.68),
        )
        if closing
        else ((-0.565, 0.61), (-0.565, 0.65), (-0.575, 0.60))
    )
    for lateral, distance in positions:
        center = handle - base.root[:3, :3] @ [lateral, -distance, handle[2]]
        base = replace(base, center=tuple(center))
        if _fits(base, places):
            return places, base, bank, balanced, handle
    raise ValueError(f"No clear approach to the {name}")


def _path(arm, bank, joint, side, end, torso, *, grip_point=None, lower=False):
    pose = dict(torso=torso, finger_joint1=-0.013, finger_joint2=0.013)
    # Turn the fingers across the short axis of each pull.
    horizontal = joint.axis[0] == 1
    grasp = (
        np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]])
        if horizontal
        else np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    )
    angles = np.array([-1.3, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25 if horizontal else -2.25 + pi / 2])
    # Mirror the joint seed to reach around the opposite side of the base.
    if side > 0:
        angles[::2] *= -1
    reach = pad_reach(arm)
    root = np.linalg.inv(arm.base.root) @ bank.root

    # A drop-down door sweeps through the center of the aisle. Park
    # beside its edge and grasp the near end of the horizontal pull.
    grip_point = grip_point or joint.handle

    def goal(angle, offset):
        door = root @ joint.transform(angle)
        wrist = door[:3, :3] @ grasp
        point = (door @ [*grip_point, 1])[:3]
        return np.column_stack((wrist, point + wrist[:, 2] * (reach + offset)))

    # Eight approach intervals, forty along the arc, eight to pull back.
    goals = [goal(0, d) for d in np.linspace(0.08, 0, 9)[:-1]]
    goals.extend(goal(q, 0) for q in np.linspace(0, end, 41))
    goals.extend(goal(end, d) for d in np.linspace(0, 0.08, 9)[1:])
    if lower:
        # Clear the falling pull before lifting the fingertips away.
        for i, frame in enumerate(goals[-8:], start=1):
            frame[1, 3] += 0.12 * min(1, i / 5)
            frame[2, 3] += 0.13 * (max(0, i - 5) / 3) ** 2
    return solve_path(arm, pose, angles, goals)


class HingedDoorStation(HandleStation):
    def __init__(self, seed, room, target, design, *, cooking=True, closing=False):
        self.seed, self.room, self.design = seed, room, design
        places = ra.kitchen(**design["recipe"]).places
        if cooking:
            places = ra.cooking_setup(places)
        self.gravity_open = target.asset in ("oven", "dishwasher") and not closing
        self.goal_angle = np.deg2rad(30)
        travel_ticks = 450
        if target.asset in ("oven", "dishwasher"):
            places, base, bank, joint, self.handle = _park_appliance(
                places, target.asset, seed, closing
            )
            side, torso = -1, 0.0
            self.grip_n = 7.0
            head_target = (-0.22, -0.43, 0.04)
            angle = Random(f"drop/{seed}").uniform(0.535, 0.554)
            if self.gravity_open:
                self.goal_angle = np.deg2rad(80)
                self.grip_n = 10.0
                head_target = (-0.51, -0.35, -0.18)
                angle = Random(f"lower/{seed}").uniform(0.32, 0.38)
                travel_ticks = 350
        elif target.asset == COLD_STORAGE:
            places, base, bank, joint, self.handle = _park_cold_storage(places, target.key)
            side, torso = -joint.axis[2], 0.25
            head_target = (0.14 * side, -0.48, 0.16)
            self.goal_angle = np.deg2rad(75)
            self.grip_n = 8.0
            angle = np.deg2rad(Random(f"cold/{seed}").uniform(77, 81))
            travel_ticks = 900
        elif target.asset == "microwave":
            from .microwave import park_microwave

            places, base, bank, joint, self.handle = park_microwave(places, wide=not closing)
            side, torso = 1, 0.33
            head_target = (0.29, -0.54, 0.12)
            angle = Random(f"microwave/{seed}").uniform(0.65, 0.75)
            if not closing:
                self.goal_angle = np.deg2rad(80)
                self.grip_n = 8.0
                head_target = (0.14, -0.48, 0.16)
                torso, angle, travel_ticks = 0.25, np.deg2rad(82), 800
        else:
            torso = 0.11
            side = 1 if target.key == "left_hinged_cabinet" else -1
            base, bank, joint, self.handle = _park(places, seed, side)
            head_target = (0.05, -0.385, -0.09)
            angle = Random(f"cabinet/{seed}").uniform(0.60, 0.77)
            # Limit arc length for wide doors to keep the wrist clear of the base.
            angle = min(angle, 0.405 / abs(joint.handle[0] - joint.pivot[0]))
        # Fix the head pitch and yaw for the full task, including withdrawal.
        sensors = tuple(
            replace(m, target_m=head_target) if m.name == "onboard" else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        self.component = bank, joint
        self.support = bank.name
        self.item = f"{bank.name}.{joint.name}"
        self.items = (self.item,)
        self.closing = closing
        self.opening = angle if closing else 0.0
        self.grip_point = (-0.17, *joint.handle[1:]) if self.gravity_open else joint.handle
        self.initial_handle = (bank.root @ joint.transform(self.opening) @ [*self.grip_point, 1])[
            :3
        ]
        self.places = tuple(base if p.name == base.name else p for p in places)
        verb = "Close" if closing else "Open"
        self.instruction = (
            f"{verb} the {target.label.lower()} in front of you, then release the handle."
        )
        if self.gravity_open:
            self.instruction = f"Pull the {target.asset} door open and move clear as it lowers."
        self._mount(base)
        self.path = _path(
            self.arm,
            bank,
            joint,
            side,
            angle,
            torso,
            grip_point=self.grip_point,
            lower=self.gravity_open,
        )
        if closing:
            self.path = self.path[::-1]
        self.approach = 0.0
        self.start = self.path[0]
        self._connect(())
        grip, release, retreat = 8 * STEP, 48 * STEP, 56 * STEP
        self.moves = [
            (grip, 225, False),
            (grip, 125, True),
            (release, travel_ticks, True),
            (release, 50, True),
            (release, 100, False),
            (retreat, 175, False),
        ]
        if self.gravity_open:
            self.moves[3:] = [
                (release, 10, True),
                (release, 1, False),
                (53 * STEP, 88, False),
                (retreat, 92, False),
                (retreat, 834, False),
            ]
        self.steps = sum(n for _, n, _ in self.moves)
