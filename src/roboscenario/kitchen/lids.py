"""Lift a free lid by its knob, keeping the vessel upright on its support."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra
from roboassets.cooking import LIDS
from roboassets.solids import body_frame

from ..tasks import LIFT_M, MAX_SHIFT_M
from . import DT, action_info
from .handle import HandleStation, solve_path
from .layout import NoWorktopError, _fits, worktop
from .outcomes import WINDOW, _clear, _first
from .station import _adjust

DUTCH_OVEN = "pbr_enameled_dutch_oven"
SAUCEPAN = "pbr_hemlagad_saucepan"


def _burner(design, x, reach, *, outward=False):
    """Face a cold front burner with space to carry the lid over the other side."""
    places = {p.name: p for p in ra.cooking_setup(ra.kitchen(**design["recipe"]).places)}
    stove = places["oven"]
    spot = "pan_front_left" if (x > 0) != outward else "pan_front_right"
    seat = stove.interaction_points()[spot]
    # The parked platform faces along its negative Y axis.
    center = seat + stove.root[:3, 0] * x - stove.root[:3, 1] * reach
    robot = replace(
        places["mobile_panda"], center=(*center[:2], 0), yaw=(stove.yaw + pi) % (2 * pi)
    )
    if not _fits(robot, places.values()):
        return None
    places[robot.name] = robot
    # Remove only the cookware already on the hob, including its detached lid.
    inverse = np.linalg.inv(stove.root)
    for name, p in list(places.items()):
        u, v, z, _ = inverse @ [*p.center, 1]
        if p.asset.movable and abs(u) < 0.381 and abs(v) < 0.30 and 0.90 <= z < 1.10:
            del places[name]
    return places, stove, seat


def _empty_spot(places, seat, offset, radius, *, deep=False):
    """Maximize the lid's edge clearance on reachable, furnished cabinet tops."""
    base = places["mobile_panda"]
    # Search beside the burner, measuring distance to boards, utensils and
    # taller appliances. The whole transfer is screened separately by _clear.
    points = np.array(
        [
            (base.root @ [-offset - np.sign(offset) * x, y, 0, 0])[:3] + seat
            for x in np.arange(0.14, 0.241, 0.01)
            for y in (np.arange(-0.115, -0.069, 0.01) if deep else np.arange(-0.04, 0.051, 0.01))
        ]
    )
    blocked = []
    lower = points[:, :2].min(axis=0) - radius - 0.1
    upper = points[:, :2].max(axis=0) + radius + 0.1
    for p in places.values():
        low, high = p.bounds
        if p.name == base.name or high[2] <= seat[2] + 1e-5 or low[2] > seat[2] + 0.30:
            continue
        if np.any(low[:2] > upper) or np.any(high[:2] < lower):
            continue
        for part in p.asset.parts:
            if not (part.visible or part.collision):
                continue
            center = (p.root @ [*part.center, 1])[:3]
            half = abs(p.root[:3, :3]) @ part.half
            if center[2] + half[2] > seat[2] + 1e-5 and center[2] - half[2] < seat[2] + 0.30:
                gap = np.maximum(abs(points[:, :2] - center[:2]) - half[:2], 0)
                blocked.append(np.linalg.norm(gap, axis=1))
    best = None
    clearance = 0.015
    for p in places.values():
        if p.asset.name != "cabinet":
            continue
        cap = next(b for b in p.asset.parts if b.name == "cap")
        local = (points - p.center) @ p.root[:3, :3] - cap.center
        if abs(local[0, 2] - cap.half[2]) > 0.001:
            continue
        edges = np.min(cap.half[:2] - abs(local[:, :2]), axis=1)
        margin = np.minimum.reduce([edges, *blocked]) - radius
        i = int(np.argmax(margin))
        if margin[i] >= clearance:
            clearance = float(margin[i])
            best = p, points[i] + [0, 0, cap.half[2] - local[0, 2]], clearance
    return best


def _counter_transfer(design, x, reach, radius, *, deep=False):
    for offset in (x, -x):
        kitchen = _burner(design, offset, reach, outward=True)
        if kitchen:
            places, _, seat = kitchen
            spot = _empty_spot(places, seat, offset, radius, deep=deep)
            if spot:
                return kitchen, offset, spot
    raise NoWorktopError("No reachable empty counter spot beside a front burner")


def _counter(design, seed, x, cooking, **options):
    layout = worktop(design, seed, ("pot_lid",), **options)
    places = {p.name: p for p in (ra.cooking_setup(layout) if cooking else layout)}
    mug = places.pop("cortado_mug")
    base = places["mobile_panda"]
    seat = mug.center + base.root[:3, 0] * (x + 0.16)
    support = next(
        p
        for p in places.values()
        if p.asset.name == "cabinet"
        and np.all(p.bounds[0, :2] < seat[:2])
        and np.all(p.bounds[1, :2] > seat[:2])
        and abs(p.bounds[1, 2] - seat[2]) < 1e-6
    )
    return places, support, seat


def _trivet(point, yaw, heavy):
    # Fit the cork disc inside the lid's overhanging lower lip.
    stock = ra.load("heat_trivet", fidelity="L1")
    scale = 1.35 if heavy else 1.0
    cork = next(p for p in stock.parts if p.name == "cork")
    radius, height = np.multiply(cork.size, scale)
    center = (0, 0, height / 2)
    # Use a flat inscribed contact patch, inside the visible round cork.
    side = np.sqrt(2) * radius
    surface = ra.Part("surface", center, (side, side, height), cork.finish, visible=False)
    skin = replace(
        cork,
        link="fixed",
        size=(radius, height),
        center=center,
        profile=tuple((r * scale, z * scale) for r, z in cork.profile),
    )
    receiver = ra.Place("destination", ra.Asset(stock.name, (surface, skin)), point, yaw)
    return receiver, float(height)


def _under_cabinet(support, places):
    low, high = support.bounds[:, :2]
    return any(
        p.asset.name == "wall_cabinet"
        and np.all(p.bounds[0, :2] < high)
        and np.all(p.bounds[1, :2] > low)
        for p in places.values()
    )


class LidStation(HandleStation):
    component = None
    # Use waypoint indices for the approach, lift and lateral transfer.
    sample_spacing = 1.0
    approach = 0.0
    # Body 0 is the lid. The vessel also moves under contact and gravity.
    support_body = 1

    def __init__(self, seed, room, target, design, *, cooking=True):
        self.seed, self.room, self.design = seed, room, design
        self.action, self.item = target.asset, target.key
        self.vertical = self.action == "lift_lid"
        self.destination = target.destination
        self.returning = self.action == "replace_lid"
        self.to_trivet = self.action == "uncover_to_trivet"
        self.counter = self.destination == "counter" or self.returning or self.to_trivet
        self.torso_locked = self.vertical or self.counter
        rng = Random(f"{self.action}/{seed}")
        on_stove = cooking and not self.destination and seed % 3 != 2
        side = 1 if seed % 2 else -1
        x = side * rng.uniform(0.133, 0.161)
        rig = ra.robots.load_robot("mobile_panda")
        reach = -rig.interaction_points(rig.poses["lift"])["left_contact"][1]
        kitchen = _burner(design, x, reach) if on_stove else None
        heavy = kitchen is not None and seed % 3 == 0
        self.approach_m = self.advance_m = 0.0
        options = {}
        if self.counter:
            x = side * rng.uniform(0.155, 0.175)
            kitchen, x, spot = _counter_transfer(
                design, x, reach, LIDS[SAUCEPAN].radius, deep=self.to_trivet and seed % 3 == 2
            )
            self.receiver, self.landing, self.margin = spot
            self.pad = self.receiver
            side = 1 if x > 0 else -1
        elif self.destination:
            heavy = seed % 3 == 1
            if heavy:
                x = side * rng.uniform(0.151, 0.161)
            if seed % 3 == 2:
                self.approach_m = rng.uniform(0.115, 0.145)
                self.advance_m = rng.uniform(0.045, 0.060)
            options = dict(
                margin=0.35 if heavy else 0.296,
                edge_range=(0.143, 0.15) if heavy else (0.128, 0.144),
                travel=(-self.approach_m, self.advance_m),
            )
        try:
            places, support, seat = kitchen or _counter(design, seed, x, cooking, **options)
        except NoWorktopError:
            if not (self.destination and heavy):
                raise
            # The narrowest galley counters only fit the smaller pair.
            heavy = False
            places, support, seat = _counter(
                design, seed, x, cooking, margin=0.296, edge_range=(0.128, 0.144)
            )
        base = places["mobile_panda"]
        if self.approach_m:
            base = replace(base, center=tuple(base.center + self.approach_m * base.root[:3, 1]))
            places[base.name] = base
            if _under_cabinet(support, places):
                # The raised wrist reaches 61 mm behind the knob. Keep both
                # ends of the transfer under the open strip of countertop.
                # The start stays fixed, so the new path is inside the tested aisle.
                cap = next(p for p in support.asset.parts if p.name == "cap")
                edge = (seat - support.center) @ support.root[:3, 1] - cap.center[1] + cap.half[1]
                shift = max(0.0, edge - (LIDS[SAUCEPAN].radius + 0.012))
                seat = seat + shift * base.root[:3, 1]
                self.approach_m -= shift
                self.advance_m = 0.035
        self._mount(base)
        self.drive = None
        if self.approach_m:
            from .drive import StraightDrive

            self.drive = StraightDrive(self.arm)
        self.support = support.name
        kind = DUTCH_OVEN if heavy else SAUCEPAN
        vessel = "Dutch oven" if heavy else "saucepan"
        location = "on the counter"
        if kitchen:
            location = "on the front-left burner" if x > 0 else "on the front-right burner"
        self.instruction = f"Lift the lid off the {vessel} {location} and hold it to the side."
        if self.vertical:
            self.instruction = (
                f"Lift the lid straight up and hold it above the {vessel} {location}."
            )
        self.spec = LIDS[kind]
        asset = ra.load(kind, fidelity="L1")
        knob = next(p for p in asset.parts if p.name == self.spec.knob)
        # The saucepan's origin is halfway along its handle. Center the bowl
        # itself over the burner, with the long handle pointing along the worktop.
        yaw = base.yaw + (pi if x > 0 else 0)
        center = seat + side * knob.center[0] * base.root[:3, 0]
        if self.destination:
            # Keep a saucepan handle clear of the landing spot and the front edge.
            yaw = base.yaw if heavy else base.yaw - pi / 2
            center = seat + knob.center[0] * base.root[:3, 1]
            self.placement_side = "right" if side > 0 else "left"
            self.instruction = (
                f"Lift the lid off the {vessel} and set it on the cork trivet "
                f"to the {self.placement_side}."
            )
            if self.counter and not self.to_trivet:
                self.instruction = (
                    f"Lift the lid off the {vessel} and put it on an empty spot "
                    f"on the counter to the {self.placement_side}."
                )
        self.pot, self.object = ra.split_lid(ra.Place("pot", asset, tuple(center), yaw))
        self.rim = self.object.center
        if self.counter:
            # The collision shell starts at the pot seat. Its visible lip hangs
            # below that plane and rests on the counter once clear of the pot.
            self.floor = max(
                part.half[2] - part.center[2] for part in self.object.asset.parts if part.visible
            )
        self.bodies = self.items = (self.object.name, self.pot.name)
        self.places = (*places.values(), self.object, self.pot)
        self.grip_n = 15.0 if heavy else 4.5

        name, neutral = ("lift", -0.16) if x < 0 else ("lower", 0.16)
        template = _adjust(self.arm.rig, self.arm.rig.poses[name], x - neutral)
        template["torso"] += seat[2] - self.arm.points(template)["left_contact"][2]
        template["finger_joint1"] = template["finger_joint2"] = 0.0

        def pose(height):
            return self.arm.coordinates(dict(template, torso=template["torso"] + height))

        # Align the lower pair of pad contacts with the outer face of the cap.
        grab = knob.center[2] + 0.009
        high = grab + rng.uniform(0.098, 0.116)
        goal = -side * rng.uniform(0.155, 0.18)
        if self.to_trivet:
            self.counter_name = self.receiver.name
            self.receiver, self.floor = _trivet(tuple(self.landing), base.yaw, False)
            self.pad = self.receiver
            self.items = (*self.bodies, self.receiver.name)
            self.places = (*self.places, self.receiver)
        elif self.destination and not self.counter:
            if heavy:
                goal = -side * rng.uniform(0.176, 0.188)
            point = seat + base.root[:3, :3] @ [goal - x, -self.advance_m, 0]
            self.receiver, self.floor = _trivet(tuple(point), base.yaw, heavy)
            self.landing = point
            self.pad = self.receiver
            self.items = (*self.bodies, self.receiver.name)
            self.places = (*self.places, self.receiver)
        self.start = pose(grab + 0.072)
        pinch = pose(grab)
        raised = pose(high)
        if self.torso_locked:
            self._arm_lift(pinch, raised)
            if self.counter:
                self._arm_place(seat, high - grab + self.spec.seat - self.floor)
        else:
            self._transfer(pinch, raised, goal)
            if self.destination:
                self._set_down(high - grab + self.spec.seat - self.floor)
        if self.returning:
            self._return_lid()
        self.steps = sum(n for _, n, _ in self.moves)
        mount = self.drive.arm if self.drive else self.arm
        contents = [base, support, self.object, self.pot]
        if self.counter and not self.to_trivet:
            # Offset only the solver contact plane by the lip depth. The
            # rendered counter and the overlap screen retain the actual cap.
            cap = next(b for b in self.pad.asset.parts if b.name == "cap")
            contact = replace(cap, center=tuple(np.array(cap.center) + [0, 0, self.floor]))
            contents.append(replace(self.pad, asset=ra.Asset("counter", (contact,))))
        elif self.destination:
            contents.append(self.pad)
        session = mount.connect(
            contents,
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()

    def _arm_lift(self, pinch, raised):
        """Follow the tomato pickup phases with a stationary torso and base."""
        names = self.model.joint_names
        self.locked = [names.index(name) for name in ("left_wheel", "right_wheel", "torso")]
        high = dict(zip(names, raised, strict=True))
        wrist = self.arm.rig.site_frames(high)["wrist"][:3]
        low = self.arm.rig.site_frames(dict(zip(names, pinch, strict=True)))["wrist"][:3]
        path = solve_path(
            self.arm,
            {"torso": high["torso"]},
            np.array([high[f"joint{i}"] for i in range(1, 8)]),
            np.linspace(wrist, low, 25),
        )
        self.start = self.arm.coordinates("carry")
        self.start[self.jaws] = 0
        self.start[self.locked] = raised[self.locked]
        limits = self.model.limits.copy()
        limits[self.locked] = self.start[self.locked, None]
        self.model = replace(self.model, limits=limits)
        self.arm = replace(self.arm, physics=self.model)
        self.path = np.vstack((self.start, path))
        self.moves = [
            (1, 175, False),
            (len(path), 200, False),
            (len(path), 75, True),
            (1, 200, True),
            (1, 925, True),
        ]

    def _arm_place(self, seat, descent):
        """Carry across the range edge and lower the lid with the arm alone."""
        high = dict(zip(self.model.joint_names, self.path[1], strict=True))
        wrist = self.arm.rig.site_frames(high)["wrist"][:3]
        above = wrist.copy()
        above[:, 3] += self.arm.base.root[:3, :3].T @ (self.landing - seat)
        down = above.copy()
        down[2, 3] -= descent - 0.001
        route = np.vstack((np.linspace(wrist, above, 33), np.linspace(above, down, 33)[1:]))
        path = solve_path(
            self.arm,
            {"torso": high["torso"]},
            np.array([high[f"joint{i}"] for i in range(1, 8)]),
            route,
        )
        pickup = len(self.path) - 1
        self.path = np.vstack((self.path, self.path[-2:0:-1], path[1:]))
        top = 2 * pickup - 1
        over, low = top + 32, top + 64
        self.moves = [
            *self.moves[:3],
            (top, 200, True),
            (over, 400, True),
            (over, 50, True),
            (low, 675, True),
            (low, 100, False),
            (low - 16, 300, False),
            (low - 16, 50, False),
        ]

    def _return_lid(self):
        """Reuse the reachable wrist corridor, starting with a free lid on the counter."""
        self.instruction = (
            f"Pick up the lid from the {self.placement_side} counter "
            "and put it back on the saucepan."
        )
        self.object = replace(self.object, center=tuple(self.landing + [0, 0, self.floor]))
        self.places = tuple(self.object if p.name == self.item else p for p in self.places)
        self.landing = self.rim
        # Carry -> above counter -> knob -> above counter -> above pot -> rim.
        top, over, low = (self.moves[i][0] for i in (3, 4, 6))
        pickup = self.moves[1][0]
        self.path = np.vstack(
            (self.start, self.path[over : low + 1], self.path[low - 1 : pickup - 1 : -1])
        )
        pinch = 1 + low - over
        raised = pinch + low - over
        above = raised + over - top
        seated = above + top - pickup
        self.moves = [
            (1, 225, False),
            (pinch, 375, False),
            (pinch, 75, True),
            (raised, 350, True),
            (above, 400, True),
            (above, 50, True),
            (seated, 400, True),
            (seated, 100, False),
            (above, 250, False),
            (above, 75, False),
        ]

    def _transfer(self, pinch, raised, goal):
        # Interpolating the two end poses in joint space sweeps an arc
        # that sets a heavy lid swinging. Move the wrist straight sideways.
        q = dict(zip(self.model.joint_names, raised, strict=True))
        wrist = self.arm.rig.site_frames(q)["wrist"][:3]
        end = wrist.copy()
        end[0, 3] = goal
        path = solve_path(
            self.arm,
            {"torso": q["torso"]},
            np.array([q[f"joint{i}"] for i in range(1, 8)]),
            np.linspace(wrist, end, 17),
        )
        self.path = np.vstack((self.start, pinch, path))
        last = len(self.path) - 1
        self.moves = [
            (1, 225, False),
            (1, 75, True),
            (2, 350, True),
            (last, 350, True),
            (last, 100, True),
        ]

    def _set_down(self, descent):
        """Land the lid flat before opening the fingers and withdrawing."""
        path = self.path
        if self.drive:
            wheels = self.drive.wheels
            approach = self.approach_m / self.drive.radius
            path[1, wheels] = approach
            path[2:, wheels] = np.linspace(
                approach, approach + self.advance_m / self.drive.radius, len(path) - 2
            )[:, None]
            above = self.start.copy()
            above[wheels] = approach
            above[self.model.joint_names.index("torso")] -= 0.026
            path = np.insert(path, 1, above, axis=0)
        last = len(path) - 1
        down = path[-1].copy()
        torso = self.model.joint_names.index("torso")
        down[torso] -= descent - 0.001
        back = down.copy()
        back[torso] += 0.092
        self.path = np.vstack((path, down, back))
        pinch = 2 if self.drive else 1
        self.moves = [
            *([(1, 350, False)] if self.drive else []),
            (pinch, 225, False),
            (pinch, 75, True),
            (pinch + 1, 350, True),
            (last, 400, True),
            (last, 75, True),
            (last + 1, 725, True),
            (last + 1, 100, False),
            (last + 2, 300, False),
            (last + 2, 50, False),
        ]

    def teacher(self, grip_n, stationary=False):
        # Independent force control can leave both jaws sliding to the same
        # side when the arm accelerates. Keep their midpoint on the wrist axis.
        for effort in super().teacher(grip_n, stationary):
            state = self.world.observe()
            offset = state["arm.q"][self.jaws].mean()
            speed = state["arm.v"][self.jaws].mean()
            correction = np.clip(850 * offset + 15 * speed, -grip_n, grip_n)
            limit = self.model.effort[self.jaws]
            effort[self.jaws] = np.clip(effort[self.jaws] - correction, -limit, limit)
            if self.torso_locked:
                effort[self.locked] = 0
            yield effort

    def _on_knob(self, q, center, axes):
        # Check the measured pad midpoint and opening against the visible knob.
        joints = np.clip(q, *self.model.limits.T)
        points = self.arm.points(dict(zip(self.model.joint_names, joints, strict=True)))
        left, right = points["left_contact"], points["right_contact"]
        if self.drive:
            delta = self.drive.root(q)[:3, 3] - self.arm.base.root[:3, 3]
            left, right = left + delta, right + delta
        knob = next(p for p in self.object.asset.parts if p.name == self.spec.knob)
        offset = axes.T @ ((left + right) / 2 - center) - knob.center
        return (
            np.linalg.norm(offset[:2]) < 0.005
            and abs(offset[2]) < 0.014
            and abs(np.linalg.norm(left - right) - 2 * knob.half[0]) < 0.004
        )

    def _placement(self, data, centers, held, raised, clear, steady, events, rim):
        offset = centers - (rim if self.returning else self.landing)
        error = np.linalg.norm(offset[:, :2], axis=1)
        height = offset[:, 2] - (0 if self.returning else self.floor)
        centered = error <= (0.004 if self.returning else 0.012)
        if self.returning:
            clear = centered
            raised = raised & (height >= LIFT_M)
        released = (data["jaw_n"][:, 0] < 0.05).all(axis=1)
        supported = data["support_n"][:, 0] > 0.1
        settled = centered & clear & steady & supported & released & (abs(height) < 0.002)
        carry = _first(held & raised & clear & centered)
        release = None if carry is None else _first(released, after=carry)
        place = None if release is None else _first(settled, after=release)
        events.update(carry=carry, release=release, goal=place)
        travel = self.drive.travel(data["q"]) if self.drive else np.zeros(len(centers))
        result = dict(
            placement_error_m=float(error[-1]),
            destination=self.destination,
            placement_side=self.placement_side,
        )
        if self.counter:
            result.update(
                counter_clearance_m=self.margin,
                counter=self.counter_name if self.to_trivet else self.receiver.name,
            )
        grasp = events["grasp"]
        if carry is None or grasp is None or not held[grasp:carry].all():
            return "lost_before_destination", result
        if release is None or not released[-WINDOW:].all():
            return "not_released", result
        # A dropped lid can bounce and happen to settle on the correct target.
        # Require a controlled descent all the way to the surface before letting go.
        loss = carry + np.flatnonzero(~held[carry:])[0]
        if not centered[loss] or abs(height[loss]) > 0.004:
            return "dropped_lid", result
        if place is None or not settled[-WINDOW:].all():
            return "lid_not_settled", result
        q = np.clip(data["q"][-1], *self.model.limits.T)
        sites = self.arm.points(dict(zip(self.model.joint_names, q, strict=True)))
        if min(sites[side + "_contact"][2] for side in ("left", "right")) < centers[-1, 2] + 0.10:
            return "not_withdrawn", result
        if self.drive and (
            abs(travel[grasp] - self.approach_m) > 0.003
            or abs(travel[-1] - self.approach_m - self.advance_m) > 0.003
            or travel[carry] - travel[grasp] < 0.03
            or np.ptp(travel[-WINDOW:]) > 0.001
        ):
            return "incomplete_drive", result
        return None, result

    def score(self, data):
        inv = np.linalg.inv(body_frame(self.object.asset)[0])
        centers = data["position"][:, 0] + data["rotation"][:, 0] @ inv[:3, 3]
        axes = data["rotation"][:, 0] @ inv[:3, :3]
        pot = data["position"][:, 1]
        # The saucepan's center of mass is offset from its rim. Track the rim
        # through the measured vessel rotation, including any accidental yaw.
        frame = self.pot.root @ body_frame(self.pot.asset)[0]
        local_rim = frame[:3, :3].T @ (self.rim - frame[:3, 3])
        rim = pot + data["rotation"][:, 1] @ local_rim
        shift = np.maximum(
            np.linalg.norm(pot - pot[0], axis=1), np.linalg.norm(rim - rim[0], axis=1)
        )
        delta = centers - centers[0]
        rise = delta[:, 2]
        lateral = np.linalg.norm((centers - rim)[:, :2], axis=1)
        held = (data["jaw_n"][:, 0] > 0.2).all(axis=1)
        raised = (rise >= LIFT_M) & (data["support_n"][:, 0] < 0.1)
        clear = lateral >= 2 * self.spec.radius + 0.005
        level = axes[:, 2, 2] > np.cos(np.deg2rad(10))
        slow = np.linalg.norm(data["velocity"][:, 0], axis=1) < 0.015
        grasp = _first(held)
        lift = _first(held & raised)
        centered = lateral <= 0.010
        goal = held & raised & (centered if self.vertical else clear) & level & slow
        events = dict(grasp=grasp, lift=lift, goal=_first(goal))
        placement = {}
        failure = None
        if (
            not (data["support_n"][1 : WINDOW + 1, 0] > 0.1).all()
            or (not self.returning and np.linalg.norm(centers[0] - rim[0]) > 0.001)
            or (self.returning and not clear[0])
            or np.linalg.norm(centers[0] - self.object.center) > 0.001
        ):
            failure = "lid_not_seated"
        elif grasp is None or lift is None or grasp >= lift:
            failure = "no_grasped_lift"
        elif self.torso_locked and (
            np.any(data["effort"][:, self.locked] != 0)
            or not np.allclose(
                data["q"][:, self.locked], self.start[self.locked], atol=1e-7, rtol=0
            )
        ):
            failure = "base_or_torso_moved"
        elif not self._on_knob(data["q"][grasp], centers[grasp], axes[grasp]):
            failure = "missed_knob"
        elif not self.destination and not held[grasp:].all():
            failure = "lost_lid"
        elif (
            shift.max() > MAX_SHIFT_M
            or (data["jaw_n"][:, 1] > 0.1).any()
            or (data["rotation"][:, 1, 2, 2] < 0.999).any()
        ):
            failure = "pot_disturbed"
        elif self.vertical and not centered[grasp:].all():
            failure = "lid_off_center"
        elif not self.vertical and not self.returning and not clear[-WINDOW:].all():
            failure = "lid_not_clear"
        elif self.destination:
            failure, placement = self._placement(
                data, centers, held, raised, clear, level & slow, events, rim
            )
        elif not goal[-WINDOW:].all():
            failure = "lid_not_steady"
        if failure is None and data["contact_n"].max() > 0.1:
            failure = "jaw_hit_fixture"
        elif failure is None and not _clear(self, data, moving=self.bodies):
            failure = "scenery_overlap"
        if self.vertical:
            placement = dict(
                lateral_drift_m=float(lateral.max()),
                other_shift_m=float(shift.max()),
                shifts_m={"pot": float(shift.max())},
            )
        elif self.returning:
            placement.update(goal_met=failure is None, rim_error_m=float(lateral[-1]))
        else:
            placement.update(
                goal_met=failure is None,
                lid_clearance_m=float(lateral[-1] - 2 * self.spec.radius),
            )
        if self.to_trivet:
            ticks = [events.get(key) for key in ("lift", "carry", "goal")]
            if failure is None and not ticks[0] < ticks[1] < ticks[2]:
                failure = "invalid_transfer_order"
            placement.update(step_ticks=ticks, goal_met=failure is None)
        return dict(
            **placement,
            **(action_info(self, data["q"]) if self.destination else {}),
            passed=failure is None,
            failure=failure,
            events=events,
            peak_rise_m=float(rise.max()),
            final_delta_m=delta[-1].tolist(),
            pot_shift_m=float(shift.max()),
        )
