"""Retrieve a loose utensil from a closed drawer with the parked arm."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra
from roboassets.solids import body_frame

from . import DT
from .handle import STEP, pad_reach, solve_path
from .layout import NoWorktopError, _fits
from .outcomes import _clear, _first
from .transfers import TransferPlan, _point


class DrawerRetrieval(TransferPlan):
    opening = 0.0
    closing = False
    grip_n = 5.0
    destination = "counter"
    instruction = (
        "Open the top drawer, lift out the peeler, carry it over the counter and set it down."
    )

    def __init__(self, seed, room, target, design):
        self.seed, self.room, self.design = seed, room, design
        places = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        banks = [p for p in places if p.asset.name == "drawers"]
        Random(seed).shuffle(banks)
        robot = next(p for p in places if p.name == "mobile_panda")
        # Side clearance, standoff, drawer travel, utensil x and landing xy
        # in the bank frame. Keep the full 221 mm tool on both surfaces.
        x, y, travel, tool_x, landing = (
            (-0.47, -0.76, 0.41, -0.157, (-0.05, -0.155)),
            (-0.47, -0.75, 0.40, 0.075, (-0.125, -0.18)),
            (-0.53, -0.76, 0.37, -0.024, (-0.221, -0.19)),
        )[seed % 3]
        for bank in banks:
            base = replace(
                robot, center=tuple(_point(bank, (x, y, 0))), yaw=(bank.yaw + pi) % (2 * pi)
            )
            if bank.asset.bounds[1, 0] >= abs(landing[0]) + 0.025 and _fits(base, places):
                break
        else:
            raise NoWorktopError("No clear side approach to a top drawer")
        joint = max(bank.asset.joints, key=lambda j: j.handle[2])
        self.component = bank, joint
        self.support = bank.name
        self.receiver = self.pad = bank
        self.initial_handle = _point(bank, joint.handle)
        self.item = f"{bank.name}.{joint.name}"
        bottom = next(b for b in bank.asset.parts if b.name == joint.name + "_bottom")
        z = bottom.center[2] + bottom.half[2]
        point = _point(bank, (tool_x, travel - 0.504, z))
        self.landing = _point(bank, (*landing, 0.9144))
        self.tool = ra.Place(
            target.asset, ra.load(target.asset, fidelity="L1"), tuple(point), base.yaw
        )
        self.items = self.item, self.tool.name
        self.bodies = (self.tool.name,)
        self.torso, self.height, self.floor = 0.107, 0.145, 0.0
        self.offset = np.array([0, -0.032, 0.018])
        plate = next(b for b in base.asset.parts if b.name == "mount_plate")
        focus = np.array([-0.42, -0.37, 0.85 - self.torso]) - plate.center
        # Look past the elbow from the opposite shoulder for the near-side tool.
        eye = (-0.26, 0.05, 0.80) if tool_x < -0.1 else (0.26, -0.13, 0.75)
        sensors = tuple(
            replace(m, eye_m=eye, target_m=tuple(focus), fovy_deg=65) if m.name == "onboard" else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        prefix = f"{bank.name}__{joint.name}_bottom__"
        # Reserve a clear strip for the tool and open jaws at reset.
        layout = []
        for p in places:
            if p.name.startswith(prefix) or p.name == target.asset:
                continue
            if p.asset.movable:
                dx, dy, dz = abs(bank.root[:3, :3].T @ (p.center - self.landing))
                if dx < 0.085 and dy < 0.16 and dz < 0.04:
                    continue
            layout.append(base if p is robot else p)
        self.places = (*layout, self.tool)
        self._mount(base)
        # Plan for the expected pickup location. Only the drawer bottom
        # actually moves the loose body from its initial position.
        self._route(point + travel * (bank.root[:3, :3] @ joint.axis), base)
        self._pull(travel)
        session = self.arm.connect(
            [base, bank, self.tool],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _pull(self, travel):
        # Yaw the horizontal wrist toward the parked chassis while keeping
        # the jaws vertical. Lift clear of the drawer before pitching down.
        yaw = -0.86
        c, s = np.cos(yaw), np.sin(yaw)
        root = self.arm.base.root
        x, y, z = root[:3, :3].T @ (self.initial_handle - root[:3, 3])
        reach = pad_reach(self.arm)
        opened = round(travel / STEP)
        goals = [
            np.array([[0, c, -s, x - s * reach], [0, s, c, y + c * reach + i * STEP], [1, 0, 0, z]])
            for i in range(opened + 8)
        ]
        high = goals[-1].copy()
        high[2, 3] += 0.26
        goals.extend(np.linspace(goals[-1], high, 25)[1:])
        angles = np.array([-1.3 + yaw, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25])
        pull = solve_path(self.arm, {"torso": self.torso}, angles, goals)
        end = len(pull)
        self.path = np.vstack((pull, self.path))
        self.approach = 8
        self.start = self.path[self.approach]
        self.moves = [
            (0, 225, False),
            (0, 125, True),
            (opened, 775, True),
            (opened, 75, True),
            (opened, 125, False),
            (opened + 7, 175, False),
            (end - 1, 375, False),
            (end, 625, False),
            *((i + end, n, g) for i, n, g in self.moves),
        ]
        self.steps = sum(n for _, n, _ in self.moves)

    def score(self, data):
        slide = data["travel"]
        pull, tool = data["jaw_n"].transpose(1, 0, 2)
        pulling = (pull > 0.2).all(axis=1)
        clear = (pull < 0.05).all(axis=1)
        held = (tool > 0.2).all(axis=1)
        released = (tool < 0.05).all(axis=1)
        supported = data["support_n"][:, 0] > 0.1
        rotation = data["rotation"][:, 0]
        inv = np.linalg.inv(body_frame(self.tool.asset)[0])
        root = data["position"][:, 0] + rotation @ inv[:3, 3]
        delta = root - self.landing
        distance = np.linalg.norm(delta[:, :2], axis=1)
        rise = root[:, 2] - root[0, 2]
        events = {}

        def result(error):
            return dict(
                passed=error is None,
                failure=error,
                events=events,
                step_ticks=[events.get(k) for k in ("open", "lift", "carry", "place")],
                source="drawer",
                destination=self.destination,
                opening_m=float(slide[-1]),
                peak_rise_m=float(rise.max()),
                placement_error_m=float(distance[-1]),
            )

        def event(name, mask):
            after = next(reversed(events.values())) + 1 if events else 0
            events[name] = _first(mask, after=after)
            return events[name] is not None

        if abs(slide[0]) > 0.001 or np.linalg.norm(root[0] - self.tool.center) > 0.002:
            return result("invalid_start")
        if np.any(data["effort"][:, self.locked]) or not np.allclose(
            data["q"][:, self.locked], self.start[self.locked], atol=1e-7, rtol=0
        ):
            return result("base_or_torso_moved")
        wide = slide >= 0.35
        if (
            not event("pull", pulling & (slide < 0.005))
            or not event("wide", pulling & wide)
            or not event("open", clear & wide)
        ):
            return result("drawer_not_opened")
        if (
            not pulling[events["pull"] : events["wide"] + 1].all()
            or not (wide & clear)[events["open"] :].all()
        ):
            return result("lost_drawer_control")
        if not released[: events["open"]].all() or not event("grasp", held & supported):
            return result("no_drawer_pickup")
        bank, joint = self.component
        expected = self.tool.center + np.outer(slide, bank.root[:3, :3] @ joint.axis)
        if np.max(np.linalg.norm((root - expected)[: events["grasp"]], axis=1)) > 0.005:
            return result("displaced_before_pickup")
        if not event("lift", held & ~supported & (rise >= 0.08)):
            return result("no_grasped_lift")
        if not event("carry", held & ~supported & (distance < 0.025) & (delta[:, 2] > 0.08)):
            return result("lost_before_counter")
        if not held[events["grasp"] : events["carry"] + 1].all():
            return result("lost_grasp")
        if not event("release", released):
            return result("not_released")
        carry = events["carry"]
        loss = carry + np.flatnonzero(~held[carry:])[0]
        if (
            # The gripper still carries much of the 0.35 N tool as it touches down.
            not (data["support_n"][loss - 5 : loss, 0] > 0.05).all()
            or distance[loss] > 0.025
            or abs(delta[loss, 2]) > 0.006
        ):
            return result("dropped_before_counter")
        settled = released & supported & (distance < 0.025) & (abs(delta[:, 2]) < 0.002)
        settled &= np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.01
        if not event("place", settled) or not settled[events["place"] :].all():
            return result("not_settled_on_counter")
        if (data["contact_n"] > 0.1).any():
            return result("jaw_hit_fixture")
        if not _clear(self, data):
            return result("scenery_overlap")
        return result(None)
