"""Push a fully lowered appliance door shut from the leading edge."""

from dataclasses import replace
from math import pi

import numpy as np
import roboassets as ra
from roboassets.dynamics import Spring

from .handle import HandleStation, solve_path
from .layout import _fits


def raised_bay(places, name):
    # The underside pull faces the floor at full opening. Use a raised
    # installation so the arm can reach the exposed edge from the aisle.
    old = next(p for p in places if p.asset.name == name)
    panel = next(p for p in old.asset.parts if p.name == "panel")
    hinge = next(j for j in old.asset.joints if j.name == "door")
    edge = (0.0, panel.center[1], panel.center[2] + panel.half[2])
    # A preloaded hinge balances gravity at 81 degrees. After the initial
    # push the closer supplies the remaining torque and the damper limits speed.
    joint = replace(hinge, handle=edge, spring=Spring(1.8, rest=-6.8), damping=7.0)
    asset = replace(old.asset, joints=tuple(joint if j == hinge else j for j in old.asset.joints))
    rise = 0.216
    bank = replace(old, asset=asset, center=tuple(np.array(old.center) + [0, 0, rise]))
    height = bank.center[2]
    block = ra.Part(
        "base", (0.0, 0.0, height / 2), (panel.size[0], 0.55, height), panel.finish, bevel=0.005
    )
    plinth = ra.Place(
        "raised_bay", ra.Asset("raised_bay", (block,)), (*old.center[:2], 0.0), old.yaw
    )
    result = [plinth]
    for p in places:
        if p is old:
            result.append(bank)
        elif p.name.startswith(old.name + "__"):
            result.append(replace(p, center=tuple(np.array(p.center) + [0, 0, rise])))
        elif (
            p.bounds[0, 2] >= old.bounds[1, 2] - 0.045
            and p.bounds[0, 2] < bank.bounds[1, 2]
            and np.all(p.bounds[1, :2] > old.bounds[0, :2])
            and np.all(p.bounds[0, :2] < old.bounds[1, :2])
        ):
            # Clear loose articles over this bay before raising the appliance.
            continue
        else:
            result.append(p)
    return tuple(result), bank, joint


class WideCloseStation(HandleStation):
    closing = True
    opening = np.deg2rad(81.0)
    grasp_surface = "panel"
    contact_half = (0.05, 0.024, 0.024)

    def __init__(self, seed, room, target, design, *, cooking=True, closing=True):
        self.seed, self.room, self.design = seed, room, design
        places = ra.kitchen(**design["recipe"]).places
        if cooking:
            places = ra.cooking_setup(places)
        places, bank, joint = raised_bay(places, target.key)
        self.component = bank, joint
        self.support = bank.name
        self.item = f"{bank.name}.door"
        self.items = (self.item,)
        self.handle = (bank.root @ [*joint.handle, 1])[:3]
        self.initial_handle = (bank.root @ joint.transform(self.opening) @ [*joint.handle, 1])[:3]
        robot = next(p for p in places if p.name == "mobile_panda")
        base = replace(robot, yaw=(bank.yaw + pi) % (2 * pi))
        center = self.initial_handle - base.root[:3, :3] @ [0, -0.415, self.initial_handle[2]]
        sensors = tuple(
            replace(m, target_m=(0, -0.45, -0.15)) if m.name == "onboard" else m
            for m in base.asset.sensors
        )
        base = replace(base, center=tuple(center), asset=replace(base.asset, sensors=sensors))
        if not _fits(base, places):
            raise ValueError("No clear approach to lowered door")
        self.places = tuple(base if p is robot else p for p in places)
        self.instruction = f"Push the wide-open {target.key} door shut."
        self._mount(base)
        root = np.linalg.inv(base.root) @ bank.root

        def goal(a, d):
            point = (root @ joint.transform(a) @ [*joint.handle, 1])[:3]
            return np.column_stack((np.eye(3), point + [0, d + 0.008, 0.1034]))

        end = np.deg2rad(50.0)
        goals = [goal(self.opening, d) for d in np.linspace(0.045, 0, 9)[:-1]]
        goals.extend(goal(q, 0) for q in np.linspace(self.opening, end, 41))
        goals.extend(goal(end, d) for d in np.linspace(0, 0.09, 9)[1:])
        angles = np.array([0.0, 2.07, 0.0, 0.06, 0.0, 1.99, 0.0])
        self.path = solve_path(
            self.arm, dict(torso=0.0, finger_joint1=-0.024, finger_joint2=0.024), angles, goals
        )
        self.approach = 0.0
        self.start = self.path[0]
        self._connect(())
        self.moves = [
            (0.08, 175, False),
            (0.48, 475, False),
            (0.56, 150, False),
            (0.56, 650, False),
        ]
        self.steps = sum(n for _, n, _ in self.moves)


class DropDoorTransfer(HandleStation):
    """Open on the pull and close at the edge with one counterbalance."""

    sample_spacing = 1.0
    opening = approach = 0.0
    closing = False
    opening_moves = (
        (8, 225, False),
        (8, 125, True),
        (48, 600, True),
        (48, 75, True),
        (48, 15, False),
        (56, 200, False),
        (56, 810, False),
    )

    @staticmethod
    def balanced_hinge(unit, hinge):
        # A single preloaded spring throughout. Gravity opens the released
        # door to 83 degrees, the closer takes over near the end of the push.
        pull = next(p for p in unit.asset.parts if p.name == "pull")
        door = replace(
            hinge, handle=pull.center, spring=Spring(8.6, rest=-0.26), damping=3.0, resistance=0.22
        )
        return door

    def door_paths(self, unit, door):
        from . import cabinet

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
        return origin, opening, self._close(local, door)

    def finger_contact(self, part, surface, pos):
        if surface == "panel" and (
            part.name.endswith("_pad") or part.name.startswith("finger_joint")
        ):
            return np.all(abs(pos - self.push_edge) < (0.04, 0.04, 0.04))
        return False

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
