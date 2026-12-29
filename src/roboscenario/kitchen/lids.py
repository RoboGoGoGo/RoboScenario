"""Lift a free lid by its knob, keeping the vessel upright on its support."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra
from roboassets.cooking import LIDS
from roboassets.solids import body_frame

from ..tasks import LIFT_M, MAX_SHIFT_M
from . import DT
from .handle import HandleStation, solve_path
from .layout import _fits, worktop
from .outcomes import WINDOW, _clear, _first
from .station import _adjust

DUTCH_OVEN = "pbr_enameled_dutch_oven"
SAUCEPAN = "pbr_hemlagad_saucepan"


def _burner(design, x, reach):
    """Face a cold front burner with space to carry the lid over the other side."""
    places = {p.name: p for p in ra.cooking_setup(ra.kitchen(**design["recipe"]).places)}
    stove = places["oven"]
    spot = "pan_front_left" if x > 0 else "pan_front_right"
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


def _counter(design, seed, x, cooking):
    layout = worktop(design, seed, ("pot_lid",))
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
        rng = Random(f"{self.action}/{seed}")
        on_stove = cooking and seed % 3 != 2
        side = 1 if seed % 2 else -1
        x = side * rng.uniform(0.133, 0.161)
        rig = ra.robots.load_robot("mobile_panda")
        reach = -rig.interaction_points(rig.poses["lift"])["left_contact"][1]
        kitchen = _burner(design, x, reach) if on_stove else None
        heavy = kitchen is not None and seed % 3 == 0
        places, support, seat = kitchen or _counter(design, seed, x, cooking)
        base = places["mobile_panda"]
        self._mount(base)
        self.support = support.name
        kind = DUTCH_OVEN if heavy else SAUCEPAN
        vessel = "Dutch oven" if heavy else "saucepan"
        location = "on the counter"
        if kitchen:
            location = "on the front-left burner" if x > 0 else "on the front-right burner"
        self.instruction = f"Lift the lid off the {vessel} {location} and hold it to the side."
        self.spec = LIDS[kind]
        asset = ra.load(kind, fidelity="L1")
        knob = next(p for p in asset.parts if p.name == self.spec.knob)
        # The saucepan's origin is halfway along its handle. Center the bowl
        # itself over the burner, with the long handle pointing along the worktop.
        yaw = base.yaw + (pi if x > 0 else 0)
        center = seat + side * knob.center[0] * base.root[:3, 0]
        self.pot, self.object = ra.split_lid(ra.Place("pot", asset, tuple(center), yaw))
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
        self.start = pose(grab + 0.072)
        pinch = pose(grab)
        raised = pose(high)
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
        self.steps = sum(n for _, n, _ in self.moves)
        session = self.arm.connect(
            [base, support, self.object, self.pot],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
            center_column=True,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()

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
            yield effort

    def _on_knob(self, q, center, axes):
        # Check the measured pad midpoint and opening against the visible knob.
        joints = np.clip(q, *self.model.limits.T)
        points = self.arm.points(dict(zip(self.model.joint_names, joints, strict=True)))
        left, right = points["left_contact"], points["right_contact"]
        knob = next(p for p in self.object.asset.parts if p.name == self.spec.knob)
        offset = axes.T @ ((left + right) / 2 - center) - knob.center
        return (
            np.linalg.norm(offset[:2]) < 0.005
            and abs(offset[2]) < 0.014
            and abs(np.linalg.norm(left - right) - 2 * knob.half[0]) < 0.004
        )

    def score(self, data):
        inv = np.linalg.inv(body_frame(self.object.asset)[0])
        centers = data["position"][:, 0] + data["rotation"][:, 0] @ inv[:3, 3]
        axes = data["rotation"][:, 0] @ inv[:3, :3]
        pot = data["position"][:, 1]
        # The saucepan's center of mass is offset from its rim. Track the rim
        # through the measured vessel rotation, including any accidental yaw.
        frame = self.pot.root @ body_frame(self.pot.asset)[0]
        local_rim = frame[:3, :3].T @ (self.object.center - frame[:3, 3])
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
        goal = held & raised & clear & level & slow
        failure = None
        if (
            not (data["support_n"][1 : WINDOW + 1, 0] > 0.1).all()
            or np.linalg.norm(centers[0] - rim[0]) > 0.001
            or np.linalg.norm(centers[0] - self.object.center) > 0.001
        ):
            failure = "lid_not_seated"
        elif grasp is None or lift is None or grasp >= lift:
            failure = "no_grasped_lift"
        elif not self._on_knob(data["q"][grasp], centers[grasp], axes[grasp]):
            failure = "missed_knob"
        elif not held[grasp:].all():
            failure = "lost_lid"
        elif (
            shift.max() > MAX_SHIFT_M
            or (data["jaw_n"][:, 1] > 0.1).any()
            or (data["rotation"][:, 1, 2, 2] < 0.999).any()
        ):
            failure = "pot_disturbed"
        elif not clear[-WINDOW:].all():
            failure = "lid_not_clear"
        elif not goal[-WINDOW:].all():
            failure = "lid_not_steady"
        elif data["contact_n"].max() > 0.1:
            failure = "jaw_hit_fixture"
        elif not _clear(self, data, moving=self.bodies):
            failure = "scenery_overlap"
        return dict(
            passed=failure is None,
            failure=failure,
            events=dict(grasp=grasp, lift=lift, goal=_first(goal)),
            goal_met=failure is None,
            peak_rise_m=float(rise.max()),
            final_delta_m=delta[-1].tolist(),
            pot_shift_m=float(shift.max()),
            lid_clearance_m=float(lateral[-1] - 2 * self.spec.radius),
        )
