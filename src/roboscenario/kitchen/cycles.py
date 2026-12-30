"""Continuous loading and operation of kitchen appliances."""

from copy import copy
from dataclasses import replace

import numpy as np
from roboassets.devices import Device
from roboassets.solids import body_frame

from . import DT
from .appliance_jobs import HANDLING
from .controls import CONTROLS, ControlStation
from .dishwasher import LoadDishwasher
from .drive import StraightDrive
from .handle import solve_path
from .layout import NoWorktopError
from .microwave_storage import MicrowaveStorage
from .outcomes import _first
from .stock import score_storage


class KeySequence:
    press_keys = True

    def _operate(self, unit, *, from_right=False):
        keys = CONTROLS[self.name]
        self.secondary_surfaces = {
            **getattr(self, "secondary_surfaces", {}),
            **{k: (part, np.inf) for k, part in keys},
        }
        self.links = [next(j for j in unit.asset.joints if j.name == k) for k, _ in keys]
        self.items += tuple(unit.name + "." + k for k, _ in keys)
        microwave = self.name == "microwave"
        axes = np.array([[0.0, 1, 0], [0, 0, 1], [1, 0, 0]])
        if microwave:
            advance, torso = 0.0, 0.30
            angles = np.array([1.17, 2.38, -0.85, 0.27, -2.40, 0.42, -0.67])
        elif from_right:
            # Quick is at the far end of the panel. Drive closer, roll the
            # gripper over and yaw the fingertips toward the distant key.
            # Both strokes still move along the normal to the panel.
            advance, torso = 0.30, 0.24
            angles = np.array([1.68, 2.26, -0.47, 1.67, -1.23, 0.35, 0.55])
            yaw = np.deg2rad(10)
            c, s = np.cos(yaw), np.sin(yaw)
            axes = np.array([[0, -c, -s], [0, -s, c], [-1, 0, 0]])
        else:
            advance, torso = 0.20, 0.32
            angles = np.array([-1.94, 1.74, 0.64, 0.016, 1.63, 0.51, -1.64])
        goals = []
        for j in self.links:
            x, y, z = (np.linalg.inv(self.arm.base.root) @ unit.root @ [*j.handle, 1])[:3]
            y += advance
            if j.name == "press_key_12":
                z += 0.006

            wrist = np.array([x, y, z]) + 0.1084 * axes[:, 2]

            def button(d):
                return np.column_stack((axes, wrist + [0, d, 0]))

            if goals:
                goals.extend(np.linspace(goals[-1], button(0.045), 13)[1:])
            else:
                goals.append(button(0.045))
            goals.extend(np.linspace(button(0.045), button(-0.0005), 7)[1:])
            goals.extend(np.linspace(button(-0.0005), button(0.045), 7)[1:])
        try:
            press = solve_path(
                self.arm,
                dict(torso=torso, finger_joint1=-0.036, finger_joint2=0.036),
                angles,
                goals,
            )
        except ValueError as exc:
            raise NoWorktopError("Buttons outside working reach") from exc
        # Solve at the final parking point, then approach with the wrist
        # retracted. Wheel motion remains coupled to the chassis.
        press[:, :2] = advance / self.drive.radius
        i = len(self.path)
        top = self.path[-1].copy()
        top[2] = torso
        approach = press[0].copy()
        approach[:2] = 0
        self.path = np.vstack((self.path, top, approach, press))
        self.moves.extend(
            [
                (i, 750 if from_right else 450, False),
                (i + 1, 875, False),
                (i + 2, 400, False),
                (i + 8, 175, False),
                (i + 8, 50, False),
                (i + 14, 150, False),
                (i + 26, 375 if microwave else 700, False),
                (i + 32, 175, False),
                (i + 32, 50, False),
                (i + 38, 150, False),
            ]
        )
        self.steps = sum(n for _, n, _ in self.moves)

    def _presses(self, data):
        """Find exactly one released pair of contact-driven presses, in order."""
        unit, door = self.component
        others = [j for j in unit.asset.joints if j != door]
        hits = []
        release = 0
        forces = data["jaw_n"][:, -len(self.links) :].max(axis=2)
        for joint, jaw in zip(self.links, forces.T, strict=True):
            depth = data["other_drawers"][:, others.index(joint)] / joint.travel
            hit = _first((depth >= 0.65) & (jaw > 0.1), window=4)
            if hit is None or depth[0] > 0.1 or depth[-1] > 0.25 or jaw[-20:].max() > 0.1:
                return None
            if hit <= release or depth[: release + 1].max() > 0.1:
                return None
            # A short, earlier activation still changes the device state.
            # Disallow a second press even if only the later one was held.
            first = int(np.argmax(depth >= 0.65))
            if np.any(depth[first:hit] <= 0.25):
                return None
            release = _first(depth < 0.25, after=hit, window=1)
            if release is None or depth[release:].max() >= 0.65:
                return None
            hits.append(hit)
        for joint, values in zip(others, data["other_drawers"].T, strict=True):
            if joint not in self.links and joint.name != "rack" and abs(values).max() > 1e-5:
                return None
        return hits

    def score(self, data):
        hits = self._presses(data)
        if not hits:
            return dict(passed=False, failure="missing_or_unexpected_press")
        select, start = hits
        microwave = self.name == "microwave"
        finish = start + (round(30 / DT) if microwave else 60)
        if finish >= len(data["travel"]) or np.any(
            abs(data["travel"][select : finish + 1]) > np.deg2rad(1)
        ):
            return dict(passed=False, failure="interrupted_cycle")

        # Preserve the same physical trace for both transfer checks. The door
        # and payload must stay settled up to the measured end of heating.
        transfer = dict(data, jaw_n=data["jaw_n"][:, :-2])
        if microwave:
            before = {k: v[: finish + 1] for k, v in transfer.items()}
            loading = copy(self)
            loading.destination = self.fixture
            loading.landing = self.turntable
            load = score_storage(loading, before, self.bowl)
        else:
            load = super().score(transfer)
        if not load["passed"]:
            return load
        closed = load["events"]["close"]
        if closed >= select or np.any(data["jaw_n"][: closed + 1, -2:] > 0.1):
            return dict(passed=False, failure="premature_press")
        ticks = [*load["step_ticks"], select, start, finish]
        device = Device(self.name, dt=DT)
        for j in self.links:
            device.press(j.name.removeprefix("press_"))
        state = device.step(steps=60)
        if not device.running or state["load.current"] <= 0:
            return dict(passed=False, failure="no_power")
        effects = dict(current_a=state["load.current"])
        if microwave:
            if not 29 < device.remaining <= 30:
                return dict(passed=False, failure="wrong_duration")
            state = device.step(steps=finish - start - 60)
            if device.running or device.remaining or state["inside.temperature"] <= 293.15:
                return dict(passed=False, failure="incomplete_heating")
            effects.update(
                heating_s=(finish - start) * DT, temperature_c=state["inside.temperature"] - 273.15
            )
            after = {k: v[finish:] for k, v in transfer.items()}
            # The grasp on return starts from the actual settled position,
            # already checked against the turntable by score_storage.
            inverse = np.linalg.inv(body_frame(self.bowl.asset)[0])
            root = after["position"][0, 0] + after["rotation"][0, 0] @ inverse[:3, 3]
            payload = replace(self.bowl, center=tuple(root))
            served = score_storage(self, after, payload, retrieve=True)
            if not served["passed"]:
                return dict(passed=False, failure="return_" + served["failure"])
            ticks.extend(finish + t for t in served["step_ticks"])
            load.update(
                destination="counter",
                load_error_m=load["placement_error_m"],
                placement_error_m=served["placement_error_m"],
                door_angle_rad=served["door_angle_rad"],
            )
            load["events"].update({"return_" + k: finish + t for k, t in served["events"].items()})
        else:
            if device.program != "Quick" or not device.wash.spraying or state["spray_arm.q"] < 0.1:
                return dict(passed=False, failure="no_quick_wash")
            effects.update(program=device.program, spray_angle_rad=state["spray_arm.q"])
        body = self.bodies[0]
        if microwave:
            carry = [self.item, body, body, body, self.item]
            targets = [*carry, *self.items[-2:], self.item, *carry]
        else:
            rack = self.items[2]
            targets = [
                self.item,
                rack,
                body,
                body,
                body,
                rack,
                self.item,
                *self.items[-2:],
                self.item,
            ]
        return dict(
            load,
            step_ticks=ticks,
            step_targets=targets,
            appliance=self.name,
            controls=list(self.items[-2:]),
            effects=effects,
            loaded_payload=self.bodies[0],
        )

    def finger_contact(self, part, surface, pos):
        if ControlStation.finger_contact(self, part, surface, pos):
            return True
        if self.name == "microwave":
            return surface == "pull" and part.name.endswith("_pad")
        return super().finger_contact(part, surface, pos)


class QuickWash(KeySequence, LoadDishwasher):
    name = "dishwasher"
    # Give the rim of the plate clearance over the program keys.
    carry_height = 0.16
    instruction = HANDLING["load_and_start_dishwasher"].label + "."

    def _plan(self, unit, door, rack, side):
        self.drive = StraightDrive(self.arm)
        super()._plan(unit, door, rack, side)
        self._operate(unit, from_right=side > 0)


class HotBreakfast(KeySequence, MicrowaveStorage):
    name = "microwave"
    instruction = HANDLING["heat_breakfast"].label + "."

    def _plan(self, unit, base, side, pickup, land):
        super()._plan(unit, base, side, pickup, land)
        # The two door arcs are symmetric. Reverse the carry path with the
        # distinct pickup and landing times used for shelf retrieval.
        inbound, returning = self.path[::-1], self._moves(True)
        self._operate(unit)
        i = len(self.path)
        self.path = np.vstack((self.path, inbound))
        self.moves.extend([(i - 1, round(30 / DT), False), (i, 925, False)])
        self.return_tick = sum(t for _, t, _ in self.moves)
        self.return_carry = i + self.carry_index
        self.moves.extend((i + j, t, g) for j, t, g in returning)
        self.steps = sum(t for _, t, _ in self.moves)
        self.turntable = self.landing
        self.destination = "counter"
        self.landing = np.array(self.bowl.center)

    def _return_path(self, center):
        """Reach for the settled ramekin, accounting for slip during loading."""
        shift = self.arm.base.root[:3, :3].T @ (center - self.turntable)
        path = self.path.copy()
        # Approach, lift and retreat each span twelve IK intervals. Move the
        # open fingers into alignment before they reach the rim, then blend
        # back to the nominal path as the held bowl clears the turntable.
        for j in range(1, 36):
            q = self.path[self.return_carry + j]
            pose = dict(zip(self.model.joint_names, q, strict=True))
            wrist = self.arm.rig.site_frames(pose)["wrist"][:3].copy()
            wrist[:, 3] += shift * min(j / 8, 1, (36 - j) / 12)
            aligned = solve_path(self.arm, dict(torso=pose["torso"]), q[3:10].copy(), [wrist])
            path[self.return_carry + j, 3:10] = aligned[0, 3:10]
        return path

    def teacher(self, grip_n, stationary=False):
        for tick, command in enumerate(super().teacher(grip_n, stationary), 1):
            yield command
            if tick == self.return_tick and hasattr(self, "wheel_origin") and not stationary:
                # The mobile teacher knows the measured pose in this one
                # shared world. Replay needs only its recorded motor commands.
                body = self.bodies[0] + ".body"
                state = self.world.observe()
                inverse = np.linalg.inv(body_frame(self.bowl.asset)[0])
                center = state[self.world.key(body, "position")]
                rotation = state[self.world.key(body, "rotation")]
                self.path = self._return_path(center + rotation @ inverse[:3, 3])
