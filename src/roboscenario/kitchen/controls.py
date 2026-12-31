"""Contact-driven appliance controls and measured device effects."""

from dataclasses import replace
from math import cos, sin

import numpy as np
import roboassets as ra
from roboassets.devices import Device

from . import DT
from .appliance_jobs import OPERATIONS
from .handle import HandleStation, solve_path
from .layout import NoWorktopError
from .microwave import microwave_bays
from .transfers import _park, _point

# Order is significant: select a duration or program before pressing start.
CONTROLS = {
    "microwave": (("press_key_12", "key_12"), ("press_key_11", "key_11")),
    "dishwasher": (("press_key_0", "key_0"), ("press_key_3", "key_3")),
    "sink": (("cold", "lever_1"),),
    "oven": (("temperature", "temperature_knob"), ("timer", "timer_knob")),
    "espresso_machine": (("control", "switch"),),
}


OUTLETS = ((-0.0155, -0.045, 0.214), (0.0155, -0.045, 0.214))


def espresso_cycle(device, start, length):
    """Meter one shot following a measured switch press at a control tick."""
    device.switch()
    volume = np.zeros(length)
    for tick in range(start + 1, length):
        volume[tick] = device.step()["drink.volume"] * 1e6
        if not device.running:
            volume[tick:] = volume[tick]
            return volume, tick
    return volume, None


def countertop_bays(places, name):
    """Try the original worktop first, then alternatives with a clear approach."""
    machine = Device(name).place.asset if name == "espresso_machine" else None
    for room, _, unit, _, _ in microwave_bays(places, wide=True):
        if machine is not None:
            # The narrower machine fits the microwave bay. Its cup and
            # switch each need a different parking pose in front of it.
            unit = replace(
                unit,
                name=name,
                asset=machine,
                center=tuple(_point(unit, (0, -0.065, 0))),
            )
            room = tuple(p for p in room if p.name != "microwave") + (unit,)
        yield room, unit


def _staged(unit, action):
    from .loading import side_plate
    from .oven_removal import _pan

    if action in ("turn_off_faucet", "turn_on_faucet"):
        return None
    name = OPERATIONS[action].target
    if action == "start_oven":
        asset, xyz = _pan(), (0.21, -0.151, 0.547)
    elif action == "start_microwave":
        asset, xyz = ra.load("ramekin", fidelity="L1"), (-0.046, 0, 0.054)
    elif action == "start_dishwasher":
        asset, xyz = side_plate(), (-0.131, 0.104, 0.242)
    elif action == "brew_espresso":
        asset, xyz = ra.load("porcelain_demitasse", fidelity="L1"), (0, -0.055, 0.040)
    else:
        asset = ra.load("dinner_plate" if action == "rinse_plate" else "cortado_mug", fidelity="L1")
        xyz = (0, -0.011, 0.6944)
    return ra.Place("staged_" + name, asset, tuple(_point(unit, xyz)), unit.yaw)


def filled_cup(data, index, asset, volume, *, name, radius, color):
    """Place a display surface in a free vessel, including after dispensing stops."""
    from roboassets.solids import body_frame

    height = volume * 1e-6 / (np.pi * radius**2)
    surface = ra.Part("surface", (0, 0, 0), (radius, 0.001), ra.Finish(color, 0.16), "body", 0.001)
    liquid = ra.Place(name, ra.Asset(name, (surface,)))
    inverse = np.linalg.inv(body_frame(asset)[0])
    rotation = data["rotation"][:, index] @ inverse[:3, :3]
    origin = data["position"][:, index] + data["rotation"][:, index] @ inverse[:3, 3]
    position = origin + rotation[:, :, 2] * (0.005 + height[:, None])
    position[height < 0.001] = (0, 0, -1)
    return liquid, position, rotation


class LiquidDisplay:
    def render_channels(self, data):
        """Add render-only fluid geometry after simulation, never to the contact solver."""
        if getattr(self, "volume", None) is None:
            return self.places, self.component, ()
        from roboassets.model import Finish, Joint

        unit, joint = self.component
        coffee = self.name == "espresso_machine"
        liquid = Finish((93, 46, 20) if coffee else (96, 196, 239), 0.16)
        streams = OUTLETS if coffee else [(0, -0.011, 1.1025)]
        active = np.diff(self.volume, prepend=0) > 1e-6
        if not coffee:
            active = data["travel"] > 0.002
        floor = 0.040 if coffee else 0.6944
        parts = list(unit.asset.parts)
        channels = []

        # Translation stows inactive render geometry inside the closed cabinet.
        def channel(key, values, geometry):
            lift = 0.48
            x0, y0, z0, _, _ = geometry[0]
            slider = Joint(key, (0, 0, 1), lift + 0.08, (x0, y0, z0 - lift))
            channels.append((slider, np.where(values >= 0, lift + values, 0.0)))
            for i, (x, y, z, r, h) in enumerate(geometry):
                parts.append(ra.Part(f"{key}_{i}", (x, y, z - lift), (r, h), liquid, key, 0.001))

        bottom = floor + (
            getattr(self, "rinse_height", 0.022) if self.action == "rinse_plate" else 0.001
        )
        channel(
            "liquid_stream",
            np.where(active, 0.0, -1.0),
            [
                (x, y, (z + bottom) / 2, 0.0025 if coffee else 0.004, z - bottom)
                for x, y, z in streams
            ],
        )
        if self.action in ("fill_cup", "brew_espresso") and self.load.name not in self.bodies:
            radius = 0.022 if coffee else 0.026
            height = self.volume * 1e-6 / (np.pi * radius**2)
            channel(
                "liquid_surface",
                np.where(height > 0.001, height, -1.0),
                [(0, -0.055 if coffee else -0.011, floor + 0.005, radius, 0.002)],
            )
        asset = replace(
            unit.asset, parts=tuple(parts), joints=(*unit.asset.joints, *(c[0] for c in channels))
        )
        rendered = replace(unit, asset=asset)
        places = tuple(rendered if p.name == unit.name else p for p in self.places)
        return places, (rendered, joint), channels


def _control_setup(places, name, action):
    """Check parking at the switch or handle before committing to an appliance bay."""
    if name in ("microwave", "espresso_machine"):
        candidates = countertop_bays(places, name)
    else:
        candidates = ((places, next(p for p in places if p.asset.name == name)),)
    for room, unit in candidates:
        layout = {
            p.name: p
            for p in room
            if not p.name.startswith(unit.name + "__")
            and not (name == "sink" and p.name.startswith("wash_sink_"))
        }
        # Use the physical knobs' centres for bilateral contact instead of
        # the off-axis dial pointers used for visual interaction hints.
        a = unit.asset
        knobs = {k for k, _ in CONTROLS["oven"]}
        joints = tuple(
            replace(j, handle=j.pivot) if name == "oven" and j.name in knobs else j
            for j in a.joints
        )
        unit = replace(
            unit, asset=ra.Asset(name, a.parts, joints, markings=a.markings, sites=a.sites)
        )
        layout[unit.name] = unit
        load = _staged(unit, action)
        if load:
            layout[load.name] = load
        controls = CONTROLS[name]
        links = [next(j for j in joints if j.name == k) for k, _ in controls]
        first = links[0]
        dx, dy = (0, 0.84) if name == "sink" else (-0.21, 0.61)
        try:
            base = _park(layout, unit, (first.handle[0] + dx, first.handle[1] - dy))
        except NoWorktopError:
            continue
        return layout, unit, base, load, links
    raise NoWorktopError(f"No clear approach to the {name} controls")


class ControlStation(LiquidDisplay, HandleStation):
    sample_spacing = 1.0
    approach = 0.0
    grip_n = 6.0

    def __init__(self, seed, room, target, design, action):
        self.seed, self.room, self.design = seed, room, design
        self.action = action
        job = OPERATIONS[action]
        self.instruction = job.label + "."
        name = self.name = job.fixture
        places = ra.cooking_setup(ra.kitchen(**design["recipe"]).places)
        layout, unit, base, self.load, self.links = _control_setup(places, name, action)
        controls = CONTROLS[name]
        first = self.links[0]
        self.component = unit, first
        self.items = tuple(unit.name + "." + j.name for j in self.links)
        self.item = self.items[0]
        self.grasp_surface = controls[0][1]
        self.secondary_surfaces = {key: (part, np.inf) for key, part in controls[1:]}
        self.support = unit.name
        self.closing = action == "turn_off_faucet"
        self.opening = 1.1 if self.closing else 0.0
        self.initial_handle = _point(unit, (first.transform(self.opening) @ [*first.handle, 1])[:3])
        # Look past the wrist at the control face.
        mount = next(p for p in base.asset.parts if p.name == "mount_plate")
        self.torso = {"sink": 0.23, "microwave": 0.24, "espresso_machine": 0.31}.get(name, 0.16)
        aim = (np.linalg.inv(base.root) @ [*self.initial_handle, 1])[:3] - mount.center
        aim[2] -= self.torso
        sensors = tuple(
            replace(m, eye_m=(0.28, -0.11, 0.68), target_m=tuple(aim), fovy_deg=60)
            if m.name == "onboard"
            else m
            for m in base.asset.sensors
        )
        base = replace(base, asset=replace(base.asset, sensors=sensors))
        layout[base.name] = base
        self.places = tuple(layout.values())
        self._mount(base)
        self._plan(unit)
        self._connect((), fingertip=name in ("microwave", "dishwasher"))

    def _plan(self, unit):
        goals = []
        self.moves = []

        def add(goal, ticks=0, grasp=False):
            if not ticks:
                goals.append(goal)
                return
            # Project interpolated orientations back onto SO(3).
            last = goals[-1]
            for w in np.linspace(last, goal, 7)[1:]:
                u, _, v = np.linalg.svd(w[:, :3])
                w[:, :3] = u @ v
                goals.append(w)
            self.moves.append((len(goals) - 1, ticks, grasp))

        angles = np.array([-1.3, 2.38, 0.65, 0.36, 2.16, 0.5, -2.25])
        gap = 0.002
        for i, j in enumerate(self.links):
            x, y, z = (np.linalg.inv(self.arm.base.root) @ unit.root @ [*j.handle, 1])[:3]
            if self.name == "sink":
                angles = self.arm.coordinates("carry")[3:10]
                gap = 0.022

                def lever(angle, d=0):
                    c, b = cos(angle), sin(angle)
                    return np.array(
                        [
                            [b, -c, 0, x + 0.057 * (1 - c)],
                            [c, b, 0, y + 0.057 * b],
                            [0, 0, 1, z + 0.10275 + d],
                        ]
                    )

                add(lever(self.opening, 0.06))
                add(lever(self.opening), 175)
                add(lever(self.opening), 100, True)
                if not self.closing:
                    add(lever(1.1), 425, True)
                if self.action in ("fill_cup", "rinse_plate"):
                    add(lever(1.1), 300 if self.action == "fill_cup" else 575, True)
                end = 1.1 if self.action == "turn_on_faucet" else 0.0
                if end == 0:
                    end = -0.022
                    add(lever(end), 425, True)
                add(lever(end), 100)
                add(lever(end, 0.06), 175)
            elif self.name == "oven":
                gap = 0.029

                def dial(angle, d=0):
                    c, b = cos(angle), sin(angle)
                    return np.array([[-b, c, 0, x], [0, 0, 1, y + 0.098 + d], [c, b, 0, z]])

                add(dial(0, 0.06), 425 if i else 0)
                add(dial(0), 175)
                add(dial(0), 100, True)
                add(dial(0.85), 350, True)
                add(dial(0.85), 100)
                add(dial(0.85, 0.06), 175)
            else:
                reach = 0.105 if self.name == "espresso_machine" else 0.1084
                # Aim just above the wide +30 key's centre to clear the worktop.
                height = z + 0.006 if j.name == "press_key_12" else z

                def button(d):
                    return np.array(
                        [
                            [0.0, 1.0, 0.0, x],
                            [0.0, 0.0, 1.0, y + reach + d],
                            [1.0, 0.0, 0.0, height],
                        ]
                    )

                add(button(0.045), 375 if i else 0)
                add(button(-0.0005), 175)
                add(button(-0.0005), 50)
                add(button(0.045), 150)
                if self.name == "espresso_machine":
                    add(button(0.045), 2400)
        pose = dict(torso=self.torso, finger_joint1=gap - 0.038, finger_joint2=0.038 - gap)
        self.path = solve_path(self.arm, pose, angles, goals)
        if np.any(self.path < self.model.limits[:, 0]) or np.any(
            self.path > self.model.limits[:, 1]
        ):
            raise NoWorktopError("Appliance controls outside working reach")
        self.start = self.path[0]
        self.steps = sum(n for _, n, _ in self.moves)

    def finger_contact(self, part, surface, pos):
        # A fingertip can touch a selected key end-on. Only the two pads
        # touch the sides of a dial during the rotation.
        if surface not in {name for _, name in CONTROLS[self.name]}:
            return False
        if part.name in {"left_pad", "right_pad"}:
            return True
        return self.name in {"microwave", "dishwasher"} and part.name.startswith("finger_joint")

    def score(self, data):
        """Infer actions from actual pad impulses and joint travel, independent of the plan."""
        from .outcomes import _clear, _first

        def fail(reason):
            return dict(passed=False, failure=reason)

        if data["contact_n"].max() > 0.1 or data["jaw_n"][-20:].max() > 0.1:
            return fail("incidental_contact_or_no_release")
        controls = {self.links[0].name: data["travel"]}
        others = [j for j in self.component[0].asset.joints if j != self.links[0]]
        for j, values in zip(others, data["other_drawers"].T, strict=True):
            if j in self.links:
                controls[j.name] = values
            elif abs(values).max() > 1e-5:
                return fail("other_control_moved")
        if self.load:
            expected = _staged(self.component[0], self.action)
            if self.load.name in self.bodies:
                from roboassets.solids import body_frame

                index = self.bodies.index(self.load.name)
                inverse = np.linalg.inv(body_frame(self.load.asset)[0])
                rotation = data["rotation"][:, index]
                roots = data["position"][:, index] + rotation @ inverse[:3, 3]
                if (
                    np.linalg.norm(roots - expected.center, axis=1).max() > 0.01
                    or (rotation @ inverse[:3, 2])[:, 2].min() < 0.995
                    or (data["support_n"][1:, index] < 0.1).any()
                ):
                    return fail("cup_outside_stream")
            elif self.load not in self.places or not np.allclose(
                expected.root, self.load.root, atol=1e-5
            ):
                return fail("misaligned_load")
        if not _clear(self, data):
            return fail("scenery_overlap")
        device = Device(self.name, dt=DT)
        if self.name == "sink":
            return self._water(data, device)
        if any(abs(v[0]) > 1e-6 for v in controls.values()):
            return fail("control_already_active")
        ticks = []
        for i, j in enumerate(self.links):
            q = controls[j.name]
            jaw = data["jaw_n"][:, i]
            if self.name == "oven":
                mask = (q > 0.65) & (jaw > 0.2).all(axis=1)
                if not 0.7 < q[-1] < 1.0:
                    return fail("dial_setting")
            else:
                mask = (q >= 0.65 * j.travel) & (jaw.max(axis=1) > 0.1)
                if j.spring and q[-1] > 0.25 * j.travel:
                    return fail("stuck_key")
                if not j.spring and q[-1] < 0.95 * j.travel:
                    return fail("switch_off")
            hit = _first(mask, window=4)
            if hit is None or (
                ticks and (hit <= ticks[-1] or q[: ticks[-1] + 1].max() > 0.1 * j.travel)
            ):
                return fail("missing_or_reordered_contact")
            ticks.append(hit)
        result = {}
        if self.name == "oven":
            # Transfer measured dial positions to the native thermal controller.
            snap = device.world.state_dict()
            for key, v in controls.items():
                snap["state"][device.world.key("device." + key, "q")] = float(v[-1])
            device.world.restore(snap)
            device.step()
            device.switch()
            result.update(setpoint_c=device.setpoint, timer_s=device.remaining)
        elif self.name == "espresso_machine":
            volume, end = espresso_cycle(device, ticks[0], len(data["travel"]))
            first = _first(volume > 0.1, window=1)
            shot = _first(volume >= 39.9, window=1)
            if first is None or shot is None or end is None:
                return fail("incomplete_shot")
            ticks.extend((first, shot))
            result.update(espresso_ml=float(volume[-1]))
            self.volume = volume
        else:
            # Relay measured key edges to the native RoboAssets controller.
            for j in self.links:
                device.press(j.name.removeprefix("press_"))
            if self.name == "dishwasher":
                if device.program != "Quick":
                    return fail("wrong_cycle")
                result.update(program=device.program)
            elif not 29 < device.remaining <= 30:
                return fail("wrong_duration")
        if self.name != "espresso_machine":
            if ticks[-1] + 60 >= len(data["q"]):
                return fail("insufficient_observation")
            state = device.step(steps=60)
            if not device.running or state["load.current"] <= 0:
                return fail("no_power")
            result["current_a"] = state["load.current"]
            if self.name == "dishwasher":
                if not device.wash.spraying or state["spray_arm.q"] < 0.1:
                    return fail("no_spray")
                result["spray_angle_rad"] = state["spray_arm.q"]
            else:
                if state["inside.temperature"] <= 293.15:
                    return fail("no_heat")
                result["temperature_c"] = state["inside.temperature"] - 273.15
            ticks.append(ticks[-1] + 60)
        return self._result(ticks, result)

    def _result(self, ticks, effects):
        return dict(
            passed=True,
            failure=None,
            step_ticks=[int(t) for t in ticks],
            controls=list(self.items),
            appliance=self.name,
            effects=effects,
        )

    def _water(self, data, device):
        from .outcomes import _first

        # The native cold valve has linear conductance at fixed supply pressure.
        # Measure its full-open flow in the controller, integrate at robot frequency.
        limit = self.links[0].travel
        snap = device.world.state_dict()
        snap["state"][device.world.key("device.cold", "q")] = limit
        device.world.restore(snap)
        q = data["travel"]
        flow = q / limit * device.step()["cold_water.flow"] * 1e6
        self.volume = volume = np.cumsum(flow) * DT
        held = (data["jaw_n"][:, 0] > 0.2).all(axis=1)
        grasp = _first(held)
        opened = _first(held & (flow > 35))
        shut = _first(held & (flow < 1e-6), after=opened or 0)
        if grasp is None or opened is None or abs(q[0] - self.opening) > 1e-6:
            return dict(passed=False, failure="missing_valve_grasp")
        if self.action == "turn_on_faucet":
            if flow[-50:].min() < 35:
                return dict(passed=False, failure="no_flow")
            ticks = [grasp, opened, len(q) - 1]
        elif shut is None or flow[shut:].max() > 1e-6:
            return dict(passed=False, failure="valve_left_open")
        elif self.closing:
            ticks = [grasp, shut, len(q) - 1]
        else:
            serving = 100 if self.action == "rinse_plate" else 75
            reached = _first(volume >= serving, window=1)
            if (
                reached is None
                or not opened < reached < shut
                or (serving == 75 and volume[-1] > 150)
            ):
                return dict(passed=False, failure="incorrect_water_dose")
            ticks = [opened, reached, shut]
        return self._result(
            ticks, dict(dispensed_ml=float(volume[-1]), final_flow_ml_s=float(flow[-1]))
        )
