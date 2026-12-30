"""Place, brew and serve an espresso with one cup and a single physics reset."""

import numpy as np

from .appliance_transfer import ApplianceTransfer
from .controls import OUTLETS, LiquidDisplay, espresso_cycle
from .handle import solve_path
from .layout import NoWorktopError
from .transfers import _point


class CoffeeStation(LiquidDisplay, ApplianceTransfer):
    name = "espresso_machine"
    grasp_surface = "switch"
    closing = False
    opening = 0.0

    @staticmethod
    def _machine(asset):
        import roboassets as ra

        # Keep the switch physical. The steam wand, tank and other
        # attachments remain locked throughout the demonstration.
        switch = next(j for j in asset.joints if j.name == "control")
        fixed = ApplianceTransfer._machine(asset)
        parts = tuple(
            original if original.link == switch.name else frozen
            for original, frozen in zip(asset.parts, fixed.parts, strict=True)
        )
        return ra.Asset(asset.name, parts, (switch,))

    def _plan_cup(self, unit, counter, source):
        # Allow the demitasse to settle back on the grate after release.
        self._cup_path(unit, False, (0, -0.051))
        self.tray = self.landing
        self.component = unit, unit.asset.joints[0]
        switch = self.component[1]
        self.item = unit.name + "." + switch.name
        self.items = (self.item, *self.bodies)
        self.initial_handle = _point(unit, switch.handle)
        self.support = unit.name
        self.pickup_support = counter.name
        self.receiver = self.pad = counter
        self.destination = "counter"
        self.landing = source
        outbound, moves = self.path, self.moves
        self._cup_path(unit, True)
        incoming, returning = self.path, self.moves
        x, y, z = (np.linalg.inv(self.arm.base.root) @ [*self.initial_handle, 1])[:3]

        def goal(d):
            return np.array([[-1.0, 0, 0, x], [0, 0, 1, y + 0.105 + d], [0, 1.0, 0, z]])

        angles = outbound[-1, 3:10].copy()
        press = solve_path(
            self.arm,
            dict(torso=0.31, finger_joint1=-0.036, finger_joint2=0.036),
            angles,
            [goal(0.095), goal(0.045), goal(-0.0005)],
        )
        if np.any(press < self.model.limits[:, 0]) or np.any(press > self.model.limits[:, 1]):
            raise NoWorktopError("Espresso switch outside reach")
        top = outbound[-1].copy()
        top[2] = 0.31
        self.path = np.vstack([outbound, top, press, press[1], press[0], top, incoming])
        i = len(outbound)
        self.moves = moves + [
            (i, 350, False),
            (i + 1, 525, False),
            (i + 2, 200, False),
            (i + 3, 175, False),
            (i + 3, 50, False),
            (i + 4, 150, False),
            (i + 5, 2250, False),
            (i + 6, 525, False),
            (i + 7, 375, False),
        ]
        self.return_index = len(self.moves)
        self.moves.extend((i + 7 + j, n, g) for j, n, g in returning)
        self.start = self.path[0]

    def teacher(self, grip_n, stationary=False):
        from copy import copy

        from roboassets.solids import body_frame

        from .handle import HandleStation

        if stationary:
            yield from HandleStation.teacher(self, grip_n, True)
            return
        # Use simulator pose feedback only in the teacher. Recompute the
        # second grasp after settling instead of resetting the cup or arm.
        plan = copy(self)
        plan.moves = self.moves[: self.return_index]
        yield from HandleStation.teacher(plan, grip_n)
        unit = self.component[0]
        state = self.world.observe()
        key = self.bodies[0] + ".body"
        root = (
            state[self.world.key(key, "position")]
            + state[self.world.key(key, "rotation")]
            @ np.linalg.inv(body_frame(self.asset)[0])[:3, 3]
        )
        local = (np.linalg.inv(unit.root) @ [*root, 1])[:2]
        pickup = local if np.linalg.norm(root - self.tray) < 0.02 else (0, -0.055)
        plan._cup_path(unit, True, pickup)
        yield from HandleStation.teacher(plan, grip_n)

    def score(self, data):
        """Score both grasps and the switch from the uninterrupted measured trace."""
        from roboassets.devices import Device
        from roboassets.solids import body_frame

        from . import DT
        from .outcomes import _clear, _first

        def fail(reason):
            return dict(passed=False, failure=reason)

        self.volume = None
        unit, switch = self.component
        travel = data["travel"]
        key = data["jaw_n"][:, 0].max(axis=1)
        if travel[0] > 1e-6 or data["contact_n"].max() > 0.1 or key[-20:].max() > 0.1:
            return fail("incidental_contact_or_no_release")
        press = _first((travel >= 0.65 * switch.travel) & (key > 0.1), window=4)
        if (
            press is None
            or np.min(travel[press:]) < 0.65 * switch.travel
            or travel[-1] < 0.95 * switch.travel
        ):
            return fail("switch_off")
        if np.any(travel[: press - 3] >= 0.65 * switch.travel):
            return fail("premature_switch")
        inverse = np.linalg.inv(body_frame(self.asset)[0])
        rot = data["rotation"][:, 0]
        pos = data["position"][:, 0] + rot @ inverse[:3, 3]
        axis = rot @ inverse[:3, 2]
        if np.min(axis[:, 2]) < 0.95:
            return fail("tipped_cup")
        jaws = data["jaw_n"][:, 1]
        supported = data["support_n"][:, 0] > 0.1
        held = (jaws > 0.15).all(axis=1) & ~supported
        free = (jaws < 0.1).all(axis=1)
        still = (
            supported
            & free
            & (axis[:, 2] > 0.98)
            & (np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.01)
        )

        def transfer(start, origin, target):
            distance = np.linalg.norm(pos - target, axis=1)
            lift = _first(held & (pos[:, 2] > origin[2] + 0.022), after=start)
            if lift is None:
                return
            carry = _first(
                held & (np.linalg.norm(pos[:, :2] - target[:2], axis=1) < 0.022), after=lift + 1
            )
            if carry is None or not held[lift : carry + 1].all():
                return
            place = _first(still & (distance < 0.02), after=carry + 1)
            if place is not None:
                return [lift, carry, place]

        outbound = transfer(0, self.landing, self.tray)
        if not outbound or outbound[-1] >= press or np.any(key[: outbound[-1]] > 0.1):
            return fail("no_tray_placement")
        device = Device(self.name, dt=DT)
        volume, end = espresso_cycle(device, press, len(pos))
        pump = _first(volume > 0.1, window=1)
        shot = _first(volume >= 39.9, window=1)
        if pump is None or shot is None or end is None:
            return fail("incomplete_shot")
        # Both outlet streams must land inside the rim throughout dispensing.
        rim = pos + axis * 0.054
        pouring = slice(outbound[-1], end + 1)
        if not still[pouring].all() or not np.all(np.abs(pos[pouring, 2] - self.tray[2]) < 0.002):
            return fail("cup_moved_during_brew")
        for point in OUTLETS:
            outlet = _point(unit, point)
            if np.any(np.linalg.norm(rim[pouring, :2] - outlet[:2], axis=1) > 0.0225):
                return fail("missed_cup")
        inbound = transfer(end + 1, self.tray, self.landing)
        error = np.linalg.norm(pos - self.landing, axis=1)
        if not inbound or not (still & (error < 0.02))[-100:].all():
            return fail("no_service")
        if not _clear(self, data):
            return fail("scenery_overlap")
        self.volume = volume
        return dict(
            passed=True,
            failure=None,
            step_ticks=[*outbound, press, pump, shot, *inbound],
            appliance=self.name,
            controls=[self.item],
            effects=dict(espresso_ml=float(volume[-1])),
            served_cup=self.bodies[0],
            placement_error_m=float(error[-1]),
        )

    def render_bodies(self, data):
        """Keep the metered liquid surface with the same free cup through service."""
        import roboassets as ra
        from roboassets.solids import body_frame

        if getattr(self, "volume", None) is None:
            return
        radius = 0.022
        height = self.volume * 1e-6 / (np.pi * radius**2)
        surface = ra.Part(
            "surface",
            (0, 0, 0),
            (radius, 0.001),
            ra.Finish((93, 46, 20), 0.16),
            "body",
            0.001,
        )
        liquid = ra.Place("espresso", ra.Asset("espresso", (surface,)))
        inverse = np.linalg.inv(body_frame(self.asset)[0])
        rotation = data["rotation"][:, 0] @ inverse[:3, :3]
        origin = data["position"][:, 0] + data["rotation"][:, 0] @ inverse[:3, 3]
        # Stow the surface below the room until there is liquid in the cup.
        position = origin + rotation[:, :, 2] * (0.005 + height[:, None])
        position[height < 0.001] = (0, 0, -1)
        yield liquid, position, rotation
