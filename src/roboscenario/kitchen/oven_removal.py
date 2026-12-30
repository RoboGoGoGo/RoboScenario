"""Remove an empty miniature loaf pan from a cool oven."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from . import DT
from .handle import solve_path
from .layout import NoWorktopError
from .loading import _clear_pickup
from .transfers import _frozen, _park, _point
from .wide_close import DropDoorTransfer, raised_bay


def _pan():
    # Preserve the rolled rim's circular cross section on the individual tin.
    stock = ra.load("bread_pan_210mm", fidelity="L1")
    scale = np.array([0.082 / 0.21, 0.068 / 0.103, 0.046 / 0.071])
    parts = []
    for p in stock.parts:
        size = scale
        if p.round_axis:
            size = np.where(np.array(list("xyz")) == p.round_axis, scale, min(scale))
        parts.append(
            replace(
                p,
                size=tuple(p.size * size),
                center=tuple(p.center * scale),
                mass=p.mass * np.prod(scale),
                bevel=p.bevel * min(scale),
            )
        )
    return replace(stock, name="mini_loaf_pan", parts=tuple(parts))


class OvenRemoval(DropDoorTransfer):
    grip_n = 5.0
    destination = "counter"
    instruction = "Open the cool oven, lift the mini loaf pan from the upper rack, bring it out, set it on the counter and shut the oven."

    def __init__(self, seed, room, target, design, *, load=False):
        self.load = load
        self.seed, self.room, self.design = seed, room, design
        kitchen = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        scene, unit, j = raised_bay(kitchen, "oven")
        layout = {
            p.name: p
            for p in scene
            if p.name != target.asset and not p.name.startswith(unit.name + "__")
        }
        door = self.balanced_hinge(unit, j)
        unit = replace(unit, asset=replace(unit.asset, joints=(door, *unit.asset.joints[1:])))
        layout[unit.name] = unit
        side = 1 if seed % 2 else -1
        # Two counter depths keep the fingers clear after release.
        x, y = (0.61, -0.151) if side > 0 and seed % 3 != 2 else (0.539, -0.207)
        self.landing = _point(unit, (side * x, y + 0.008, 0.9144 - unit.center[2]))
        for p in scene:
            if p.asset.name not in ("cabinet", "drawers"):
                continue
            low, high = p.bounds
            if (
                abs(high[2] - 0.9144) < 0.001
                and np.all(low[:2] < self.landing[:2] - 0.05)
                and np.all(high[:2] > self.landing[:2] + 0.05)
            ):
                counter = p
                break
        else:
            raise NoWorktopError("No adjacent oven counter")
        _clear_pickup(layout, counter, self.landing, (0.08, 0.105))
        self.component = unit, door
        self.support = self.pickup_support = unit.name
        self.receiver = self.pad = counter
        self.item = unit.name + ".door"
        self.items = (self.item, target.asset)
        self.bodies = (target.asset,)
        self.initial_handle = _point(unit, (side * 0.17, -0.36, 0.718))
        self.push_edge = (side * 0.24, *j.handle[1:])
        self.pan = ra.Place(
            target.asset,
            _pan(),
            tuple(_point(unit, (side * 0.21, -0.151, 0.547))),
            unit.yaw + np.pi / 2,
        )
        if load:
            self.instruction = "Open the cool oven, carry the mini loaf pan from the counter to the upper rack and close the oven."
            self.pickup_support = counter.name
            self.destination = "oven"
            self.receiver = self.pad = unit
            start, self.landing = self.landing, np.array(self.pan.center)
            self.pan = replace(self.pan, center=tuple(start))
        base = _park(layout, unit, (side * 0.575, -0.96))

        def camera(m):
            if m.name == "wrist":
                # Set the lens back along the tool axis so that it clears
                # the burner dial as the gripper passes the control panel.
                return replace(m, eye_m=(0, -0.084, 0.005))
            if m.name != "onboard":
                return m
            return replace(
                m,
                eye_m=(-side * 0.26, -0.14, 0.79),
                target_m=(side * 0.32, -0.53, 0.0),
                fovy_deg=78,
            )

        sensors = tuple(camera(m) for m in base.asset.sensors)
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        layout[base.name] = base
        self.places = (*layout.values(), self.pan)
        self._mount(base)
        self._plan(unit, side, x, y)
        contact = replace(counter, asset=_frozen(counter.asset, {}))
        session = self.arm.connect(
            [base, unit, contact, self.pan],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world, self.contact_parts = session.world, session.contact_parts
        self.initial = self.world.state_dict()

    def _plan(self, unit, side, x, y):
        door = self.component[1]
        _, opening, close = self.door_paths(unit, door)
        # Keep the wrist below the fascia until the pan has cleared the oven.
        angle = np.deg2rad(28)
        c, s = np.cos(angle), np.sin(angle)

        def g(x, y, h):
            return np.array(
                [
                    [1, 0, 0, x - 0.575],
                    [0, s, c, -0.96 - y + 0.0934 * c],
                    [0, -c, s, h + 0.024 + 0.0934 * s],
                ]
            )

        steps = [
            g(0.21, -0.32, 0.7774),
            g(0.21, -0.159, 0.7774),
            g(0.21, -0.159, 0.8114),
            g(0.21, -0.423, 0.8114),
            g(0.21, -0.423, 0.991),
            g(x, -0.423, 0.991),
            g(x, y, 0.991),
            g(x, y, 0.9144),
            g(x, -0.32, 0.9144),
        ]
        goals = [steps[0]] + [
            w for a, b in zip(steps, steps[1:]) for w in np.linspace(a, b, 13)[1:]
        ]
        pick = solve_path(
            self.arm,
            dict(torso=0.01),
            np.array(
                [
                    0.43075605,
                    2.11693349,
                    -1.18361537,
                    0.32207348,
                    2.65085591,
                    0.22699531,
                    -1.96247366,
                ]
            ),
            goals,
        )
        if self.load:
            pick = pick[::-1]
        turn = np.vstack((opening[-1], pick[0], pick[-1], close[0]))
        turn[:, 2] = 0.215
        a = len(opening) + 2
        b = a + len(pick) + 2
        self.path = np.vstack((opening, turn[:2], pick, turn[2:], close))
        if side > 0:
            self.path[:, 3:10:2] *= -1
        self.start = self.path[0]
        self.moves = [
            *self.opening_moves,
            (a - 2, 425, False),
            (a - 1, 1375, False),
            (a, 525, False),
            (a + 12, 400, False),
            (a + 12, 125, True),
            (a + 24, 225, True),
            (a + 36, 475, True),
            (a + 48, 350, True),
            (a + 60, 625, True),
            (a + 72, 500, True),
            (a + 84, 275, True),
            (a + 84, 125, False),
            (a + 96, 375, False),
            (b - 2, 475, False),
            (b - 1, 1375, False),
            (b, 525, False),
            (b + 8, 175, False),
            (b + 68, 1100, False),
            (b + 76, 200, False),
            (b + 76, 700, False),
        ]
        if self.load:
            # Reverse the loaded segment, with a fresh grasp and release at
            # opposite endpoints. The door paths retain their forward timing.
            start = len(self.opening_moves) + 3
            durations = [375, 125, 275, 500, 625, 350, 475, 225, 125, 400]
            for i, ticks in enumerate(durations, start):
                end, _, grasp = self.moves[i]
                self.moves[i] = (end, ticks, grasp)
        self.steps = sum(t for _, t, g in self.moves)

    def score(self, data):
        from roboassets.solids import body_frame

        from .outcomes import _clear, _first

        door = data["travel"]
        shut = abs(door) < np.deg2rad(1)
        wide = door >= np.deg2rad(80)
        handle, pan = (data["jaw_n"] > 0.2).all(axis=2).T
        free, released = (data["jaw_n"] < 0.1).all(axis=2).T
        edge = data["edge_n"] > 0.1
        supported = data["support_n"][:, 0] > 0.1
        inverse = np.linalg.inv(body_frame(self.pan.asset)[0])
        rot = data["rotation"][:, 0]
        root = data["position"][:, 0] + rot @ inverse[:3, 3]
        bank = self.component[0]
        local = (root - bank.center) @ bank.root[:3, :3]
        rise = root[:, 2] - root[0, 2]
        error = np.linalg.norm(root - self.landing, axis=1)
        seated = (error < 0.015) & supported & ((rot @ inverse[:3, 2])[:, 2] > 0.98)
        still = np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.01
        events = {}
        last = 0
        region = local[:, 1] < -0.38 if self.load else local[:, 1] > -0.22
        crossing = local[:, 1] > -0.22 if self.load else local[:, 1] < -0.38
        transit = "insert" if self.load else "withdraw"
        for key, mask, window in (
            ("handle", shut & handle, 25),
            ("pull", handle & (door >= np.deg2rad(28)), 25),
            ("open", wide & free, 25),
            ("grasp", pan & supported, 25),
            ("lift", pan & ~supported & (rise > 0.022) & region, 25),
            (transit, pan & ~supported & crossing, 25),
            ("land", pan & seated, 25),
            ("place", seated & released & still, 250 if self.load else 25),
            ("edge", wide & edge, 5),
            ("push", edge & (door < np.deg2rad(55)), 5),
            ("close", shut & ~edge, 25),
        ):
            last = _first(mask, after=last, window=window)
            if last is None:
                return dict(passed=False, failure="no_" + key, events=events)
            events[key] = last
        failure = None
        if not shut[0] or not handle[events["handle"] : events["pull"] + 1].all():
            failure = "lost_handle"
        elif not wide[events["open"] : events["edge"] + 1].all():
            failure = "premature_closure"
        elif (
            np.linalg.norm(root[events["grasp"]] - self.pan.center) > 0.01
            or not pan[events["grasp"] : events["land"] + 1].all()
        ):
            failure = "lost_pan"
        elif not (seated & released & still)[events["place"] :].all():
            failure = "pan_displaced"
        elif (
            not edge[events["edge"] : events["push"] + 1].all()
            or not (shut & ~edge & free)[last:].all()
        ):
            failure = "incomplete_close"
        elif np.abs(data["other_drawers"]).max(initial=0) > 0.001:
            failure = "dial_moved"
        elif data["contact_n"].max() > 0.1:
            failure = "jaw_hit_fixture"
        elif not _clear(self, data):
            failure = "scenery_overlap"
        return dict(
            passed=failure is None,
            failure=failure,
            events=events,
            step_ticks=[events[k] for k in ("open", "lift", transit, "place", "close")],
            source="counter" if self.load else "oven",
            destination=self.destination,
            placement_error_m=float(error[-1]),
            door_angle_rad=float(door[-1]),
            peak_angle_rad=float(door.max()),
        )
