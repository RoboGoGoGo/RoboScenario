"""Rinse a free side plate in the basin and carry it to the drying stand."""

from dataclasses import replace

import numpy as np
from roboassets.devices import Device
from roboassets.solids import body_frame

from . import DT
from .controls import ControlStation
from .drive import StraightDrive
from .handle import solve_path
from .layout import NoWorktopError
from .loading import _tines
from .outcomes import _clear, _first
from .transfers import TransferPlan, _park, _point


def plate_roots(plate, data):
    inverse = np.linalg.inv(body_frame(plate.asset)[0])
    rotations = data["rotation"][:, 0] @ inverse[:3, :3]
    return data["position"][:, 0] + data["rotation"][:, 0] @ inverse[:3, 3], rotations


class Rinse(ControlStation):
    rinse_height = 0.162

    def __init__(self, seed, room, design, plate):
        super().__init__(seed, room, None, design, "rinse_plate")
        sink, cold = self.component
        # A narrow rack holds the same ceramic plate edge-on in the basin.
        # The real faucet outlet sits above the rim at the initial spout angle.
        point = np.array([0, -0.011, 0.6944])
        guides = tuple(replace(p, center=(p.center[0] / 2, *p.center[1:])) for p in _tines(point))
        sink = replace(sink, asset=replace(sink.asset, parts=(*sink.asset.parts, *guides)))
        self.component = sink, cold
        self.plate = replace(plate, center=tuple(_point(sink, point)))
        self.places = tuple(
            sink if p.name == sink.name else p for p in self.places if p != self.load
        ) + (self.plate,)
        self.load = self.plate
        self.bodies = (plate.name,)
        self.items = (self.item, "sink.spout", plate.name)
        self.secondary_surfaces = {"spout": ("neck", np.array([0.022, 0.035, 0.018]))}
        self.valve_end = self.steps
        self._swing(sink)

    def _swing(self, sink):
        joint = next(j for j in sink.asset.joints if j.name == "spout")
        transform = np.linalg.inv(self.arm.base.root) @ sink.root

        def position(angle, lift):
            x, y, z, _ = transform @ joint.transform(angle) @ [*joint.handle, 1]
            c, s = np.cos(angle), np.sin(angle)
            return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z + 0.0934 + lift]])

        goals = [position(0, 0.085)]
        goals.extend(position(0, dz) for dz in np.linspace(0.085, 0, 9)[1:])
        goals.extend(position(a, 0) for a in np.linspace(0, joint.travel, 33)[1:])
        goals.extend(position(joint.travel, dz) for dz in np.linspace(0, 0.063, 9)[1:])
        path = solve_path(
            self.arm,
            dict(torso=self.torso, finger_joint1=-0.010, finger_joint2=0.010),
            self.arm.coordinates("carry")[3:10],
            goals,
        )
        i = len(self.path)
        # Clear the tall faucet neck before rolling the wrist over it.
        self.drive = StraightDrive(self.arm)
        above = np.stack([self.path[-1], self.path[-1], path[0], path[0]])
        above[:, :2] = -0.18 / self.drive.radius
        above[1:3, 2] = 0.33
        self.path = np.vstack([self.path, above, path])
        self.moves.extend(
            [(i, 300, False), (i + 1, 350, False), (i + 2, 625, False), (i + 3, 350, False)]
        )
        i += 4
        self.moves.extend(
            [
                (i, 300, False),
                (i + 8, 200, False),
                (i + 8, 125, True),
                (i + 40, 550, True),
                (i + 40, 100, False),
                (i + 48, 200, False),
            ]
        )
        self.steps = sum(t for _, t, _ in self.moves)

    def finger_contact(self, part, surface, pos):
        if surface == "neck":
            return part.name in {"left_pad", "right_pad"}
        return super().finger_contact(part, surface, pos)

    def score(self, data):
        def fail(reason):
            return dict(passed=False, failure=reason)

        result = self._water(data, Device("sink", dt=DT))
        if not result["passed"]:
            return result
        spout, hot = data["other_drawers"].T
        shut = result["step_ticks"][-1]
        if np.any(abs(hot) > 1e-5) or np.any(abs(spout[:shut]) > 1e-5):
            return fail("water_diverted")
        root, rotation = plate_roots(self.plate, data)
        if (
            np.max(np.linalg.norm(root - self.plate.center, axis=1)) > 0.004
            or np.any(rotation[:, 2, 2] < 0.998)
            or np.any(data["support_n"][1:, 0] < 0.1)
            or np.any(data["jaw_n"][:, 2] > 0.1)
        ):
            return fail("plate_outside_stream")
        jaw = data["jaw_n"][:, 1]
        held = (jaw > 0.2).all(axis=1)
        grip = _first(held & (abs(spout) < 0.02), after=shut)
        swing = _first(held & (spout >= 1), after=grip or shut)
        release = _first((jaw < 0.05).all(axis=1), after=swing or shut)
        if (
            grip is None
            or swing is None
            or release is None
            or not held[grip:swing].all()
            or spout[swing:].min() < 1.0
            or np.any(data["jaw_n"][release:] > 0.1)
        ):
            return fail("spout_not_released")
        if np.any(data["contact_n"] > 0.1) or not _clear(self, data):
            return fail("sink_collision")
        result["step_ticks"].append(release)
        result["controls"] = list(self.items[:2])
        result["effects"]["spout_angle_rad"] = float(spout[-1])
        return result


def _plate_parking(sink, pickup, landing):
    """Try the midpoint, balanced reaches, then a closer approach to the basin."""
    y = -0.61
    axes = sink.root[:3, :2].T
    a, b = axes @ (pickup - sink.center), axes @ (landing - sink.center)
    midpoint = (a[0] + b[0]) / 2
    yield midpoint, y
    # The plate is deeper in the basin than on its stand. For long spans
    # the midpoint can put it out of reach. Intersect the perpendicular
    # bisector of the two targets with the same parking line.
    if abs(b[0] - a[0]) > 1e-6:
        offset = ((b[1] - y) ** 2 - (a[1] - y) ** 2) / (2 * (b[0] - a[0]))
        if abs(offset) < abs(b[0] - midpoint):
            balanced = midpoint + offset
            yield balanced, y
            # A wide span can put the elbow over the raised appliance even
            # at the balanced pose. Edge towards the basin while shortening
            # the forward reach to both work surfaces.
            if abs(balanced - a[0]) > 0.015:
                yield balanced + np.copysign(0.015, a[0] - balanced), y + 0.030


class StagePlate(TransferPlan):
    grip_n = 5.0
    torso_locked = False
    destination = None

    def __init__(self, rinse, wash):
        self.seed, self.room, self.design = rinse.seed, rinse.room, rinse.design
        self.plate = rinse.plate
        self.item = self.plate.name
        self.items = self.bodies = (self.item,)
        self.support = "sink"
        sink = rinse.component[0]
        layout = {p.name: p for p in wash.places}
        layout[sink.name] = sink
        layout[self.item] = self.plate
        self.landing = np.array(wash.plate.center)
        self.torso, self.height, self.floor = 0.15, 0.12, 0.0
        self.offset = np.array([0, 0, 0.136])
        self.places = (wash.component[0],)
        for xy in _plate_parking(sink, np.asarray(self.plate.center), self.landing):
            try:
                base = _park(layout, sink, xy)
            except NoWorktopError:
                continue
            if not np.allclose(base.root[:3, :3], wash.plate.root[:3, :3]):
                raise NoWorktopError("The sink and plate stand must face the same aisle")
            self._mount(base)
            try:
                self._carry(self.plate.center, base, 0.105)
            except ValueError:
                continue
            # Lift the torso along the two vertical strokes so that the
            # bottom edge of the plate travels above the raised dishwasher.
            self.path[:, 2] += np.interp(
                np.arange(len(self.path)),
                [0, 24, 48, 72, 96, 120, 144],
                [0.14, 0.14, 0, 0.14, 0.14, 0, -0.04],
            )
            # A reachable wrist can put the elbow through the dishwasher
            # top during pickup. Screen the whole stroke before driving.
            if _clear(self, {"q": self.path[:73]}, moving=(), stride=1):
                break
        else:
            raise NoWorktopError("No clear, reachable transfer from basin to plate stand")
        self.places = tuple(layout.values())
        self.start = self.path[0]
        # Back out of the wall cabinet's footprint before crossing. Lower
        # the loaded wrist below the cabinet before approaching the stand.
        self.drive = StraightDrive(self.arm)
        self.path[97:121, 2] = np.linspace(0.11, 0.15, 25)[1:]
        crossing = self.path[72:97].copy()
        crossing[:, :2] = -0.16 / self.drive.radius
        low = crossing[-1].copy()
        low[2] = 0.11
        forward = low.copy()
        # The plate pitches as the base brakes. The arm's rightward
        # sweep leaves the rim slightly farther back on the crossbars.
        # Finish the last few millimeters as the open hand withdraws.
        right = (self.landing - self.plate.center) @ sink.root[:3, 0] > 0
        stop_short = 0.008 if right else 0.010
        forward[:2] = -stop_short / self.drive.radius
        lower = self.path[97:121].copy()
        lower[:, :2] = forward[:2]
        withdraw = self.path[121:].copy()
        withdraw[:, :2] = np.linspace(forward[:2], withdraw[-1, :2], len(withdraw) + 1)[1:]
        self.path = np.vstack([self.path[:73], crossing, low, forward, lower, withdraw])
        self.moves = [
            (24, 650, False),
            (48, 800, False),
            (48, 125, True),
            (72, 800, True),
            (73, 325, True),
            (97, 1000, True),
            (98, 625, True),
            (99, 325, True),
            (123, 525, True),
            (123, 125, False),
            (147, 400, False),
            (147, 125, False),
        ]
        self.steps = sum(t for _, t, _ in self.moves)
        self.locked = []

    def score(self, data):
        root, rotation = plate_roots(self.plate, data)
        held = (data["jaw_n"][:, 0] > 0.2).all(axis=1)
        free = (data["jaw_n"][:, 0] < 0.05).all(axis=1)
        supported = data["support_n"][:, 0] > 0.1
        distance = np.linalg.norm(root - self.landing, axis=1)
        grasp = _first(held & supported)
        lifted = _first(held & ~supported & (root[:, 2] > self.landing[2] + 0.05))
        land = _first(held & supported & (distance < 0.012), window=1)
        # A rim perched on one crossbar can be supported and still
        # slide. Require a level plate with its foot on the worktop.
        seated = (abs(root[:, 2] - self.landing[2]) < 0.001) & (
            rotation[:, 2, 2] > np.cos(np.deg2rad(1))
        )
        stable = supported & free & seated & (distance < 0.003)
        place = _first(stable, after=land or 0)
        if (
            None in (grasp, lifted, land, place)
            or not grasp < lifted < land < place
            or not held[grasp:land].all()
            or not stable[place:].all()
            or not np.allclose(root[:grasp], self.plate.center, atol=0.006)
        ):
            return dict(passed=False, failure="plate_not_carried_to_stand")
        if np.any(data["contact_n"] > 0.1) or not _clear(self, data):
            return dict(passed=False, failure="plate_carry_collision")
        return dict(
            passed=True,
            failure=None,
            step_ticks=[lifted, place],
            placement_error_m=float(distance[-1]),
        )
