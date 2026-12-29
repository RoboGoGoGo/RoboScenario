"""Single-goal manipulations at a clear counter, scored from contact and body state."""

from dataclasses import replace
from math import pi
from random import Random

import numpy as np
import roboassets as ra
from roboassets.model import Radial
from roboassets.solids import body_frame

from ..tasks import TABLETOP
from . import DT
from .finishes import BLUE, DARK, RED, STEEL, WHITE
from .handle import HandleStation
from .layout import worktop
from .station import Station, _adjust


def prop(name, size, mass, parts, *, center=None, compound=False):
    # The solver uses a single envelope or an assembly of contact boxes.
    proxy = ra.Part(
        "envelope", center or (0, 0, size[-1] / 2), size, DARK, "body", mass, visible=False
    )
    visuals = [replace(p, link="body", collision=False) for p in parts]
    return ra.Asset(name, (proxy, *visuals), compound=compound)


def pot():
    return ra.Asset(
        "stockpot",
        (
            ra.Part("shell", (0, 0, 0.04), (0.089, 0.079), BLUE, collision=False),
            ra.Part("interior", (0, 0, 0.0801), (0.084, 0.0005), DARK, collision=False),
            *(
                ra.Part(
                    f"lip_{i}_{sgn + 1}",
                    (0.079 * sgn * i, 0.079 * sgn * (1 - i), 0.04),
                    (0.01 if i else 0.06, 0.06 if i else 0.01, 0.08),
                    DARK,
                    visible=False,
                )
                for i in (0, 1)
                for sgn in (-1, 1)
            ),
            *(
                ra.Part(
                    f"ear_{i + 1}", (i * 0.096, 0, 0.06), (0.036, 0.02, 0.012), STEEL, bevel=0.004
                )
                for i in (-1, 1)
            ),
        ),
    )


def lid():
    return replace(
        prop(
            "pot_lid",
            (0.092, 0.06),
            0.164,
            [
                ra.Part("disc", (0, 0, 0.005), (0.092, 0.01), STEEL),
                ra.Part("rim", (0, 0, 0.010), (0.084, 0.003), BLUE),
                ra.Part("knob", (0, 0, 0.033), (0.030, 0.054), DARK),
            ],
        ),
        radial=Radial(
            0.092, ((0.008, 0.092, 0.003), (0.012, 0.031, 0.003), (0.06, 0.031, 0.003)), sides=12
        ),
    )


def pan():
    return prop(
        "pan",
        (0.085, 0.042),
        0.32,
        [
            ra.Part("skillet", (0, 0, 0.021), (0.085, 0.042), DARK),
            ra.Part("rim", (0, 0, 0.042), (0.085, 0.002), STEEL),
            ra.Part("well", (0, 0, 0.043), (0.081, 0.002), DARK),
            ra.Part("handle", (0, -0.144, 0.035), (0.03, 0.138, 0.02), DARK, bevel=0.008),
        ],
    )


class TabletopStation(HandleStation):
    def score(self, data):
        return measure(self, data)

    component = None
    destination = None
    teacher = Station.teacher

    def __init__(self, seed, room, target, design, *, cooking=True):
        self.seed, self.room, self.design = seed, room, design
        self.action = act = target.asset
        self.item = target.key
        self.instruction = TABLETOP[act][1] + "."
        rng = Random(f"{act}/{seed}")
        layout = worktop(design, seed, (self.item,))
        if cooking:
            layout = ra.cooking_setup(layout)
        places = {p.name: p for p in layout}
        mug = places.pop("cortado_mug")
        base = places["mobile_panda"]
        self._mount(base)
        self.origin = mug.center + base.root[:3, 0] * 0.16
        self.axis = base.root[:3, 0]
        top = self.origin[2]
        support = next(
            p
            for p in places.values()
            if p.asset.name == "cabinet"
            and np.all(p.bounds[0, :2] < self.origin[:2])
            and np.all(p.bounds[1, :2] > self.origin[:2])
            and abs(p.bounds[1, 2] - top) < 1e-6
        )
        self.support = support.name
        self.moves = []
        self.grip_n = 4.0
        fixed = []
        moving = []

        def place(asset, x, z=0, yaw=0, *, name=None):
            center = self.origin + self.axis * x + [0, 0, z]
            if asset.name in ("ladle", "hook", "bottle"):
                center += base.root[:3, 1] * offset
            p = ra.Place(name or asset.name, asset, tuple(center), base.yaw + yaw)
            places[p.name] = p
            (moving if asset.movable else fixed).append(p)
            return p

        def pose(x, z, yaw=0):
            name, default = ("grasp", -0.16) if x < 0 else ("serve", 0.16)
            if z >= 0.125:
                name = "lift" if x < 0 else "lower"
            q = _adjust(self.arm.rig, self.arm.rig.poses[name], x - default)
            q["torso"] += top + z - self.arm.points(q)["left_contact"][2]
            q["joint7"] -= yaw
            q["finger_joint1"] = q["finger_joint2"] = 0.0
            return self.arm.coordinates(q)

        def move(x, z, ticks, grip=False, yaw=0):
            self.moves.append((pose(x, z, yaw), ticks, grip))

        x = rng.uniform(-0.18, -0.14)
        goal = rng.uniform(0.12, 0.15)
        z0 = z1 = 0.0
        yaw0 = yaw1 = 0.0
        if act in ("slide_board", "center_pan"):
            board = act == "slide_board"
            width = 0.158 if board else 0.085
            x = rng.uniform(-0.045, -0.025)
            goal = rng.uniform(0.052, 0.075)
            if board:
                asset = ra.load("cutting_board", fidelity="L1")
                mark = ra.Part("line", (0, 0, 0.0004), (0.006, 0.20, 0.0008), RED)
                place(ra.Asset("guide", (mark,)), goal + width + 0.004)
            else:
                asset = pan()
                place(
                    ra.Asset(
                        "burner",
                        (
                            ra.Part("ring", (0, 0, 0.0003), (0.098, 0.0006), STEEL),
                            ra.Part(
                                "surface", (0, 0, 0.0007), (0.093, 0.0004), DARK, collision=False
                            ),
                        ),
                    ),
                    goal,
                )
            h = 0.017 if board else 0.024
            start = x - width - 0.058
            end = goal - width - 0.041
            self.start = pose(start, h + 0.09)
            move(start, h, 125)
            move(end, h, 275)
            move(end - 0.035, h, 75)
            move(end - 0.035, h + 0.09, 100)

        elif act == "upright_bottle":
            asset = prop(
                "bottle",
                (0.06, 0.14, 0.06),
                0.17,
                [
                    ra.Part("glass", (0, 0, 0.03), (0.06, 0.14, 0.06), BLUE, bevel=0.01),
                    ra.Part("neck", (0, -0.076, 0.03), (0.035, 0.019, 0.035), STEEL, bevel=0.005),
                    ra.Part("cap", (0, -0.09, 0.03), (0.04, 0.016, 0.04), WHITE, bevel=0.005),
                ],
            )

            x = goal = -0.16
            self.grip_n = 5.0
            offset = 0.040
            h = 0.03
            self.start = pose(x, 0.144)
            move(x, h, 175)
            move(x, h, 75, True)
            move(x, 0.158, 250, True)
            move(x, 0.158, 250, True)
            move(x, 0.07 + offset + 0.003, 150, True)
            move(x, 0.07 + offset + 0.003, 75)
            move(x, 0.16, 125)
            move(x, 0.16, 125)
        else:
            high = 0.13
            if act == "turn_mug":
                asset = replace(mug.asset, radial=replace(mug.asset.radial, sides=12))
                goal = x
                h = 0.038
                yaw0 = pi / 2
                yaw1 = pi
                high = 0.073
            elif act == "separate_cups":
                x = rng.uniform(0.04, 0.065)
                asset = replace(mug.asset, radial=replace(mug.asset.radial, sides=12))
                yaw0 = yaw1 = pi / 2
                h = 0.038
                high = 0.082
            elif act in ("cover_pot", "uncover_pot"):
                asset = lid()
                h = 0.041
                if act == "uncover_pot":
                    z0 = 0.08
                    goal = x
                else:
                    z1 = 0.08
                self.grip_n = 3.5
                place(pot(), x if z0 else goal)
                high = 0.167
            elif act == "nest_bowl":
                asset = prop(
                    "small_bowl",
                    (0.062, 0.062, 0.049),
                    0.078,
                    [
                        ra.Part.revolved(
                            "glaze",
                            [
                                (0, 0),
                                (0.023, 0),
                                (0.032, 0.035),
                                (0.032, 0.049),
                                (0.029, 0.049),
                                (0.029, 0.035),
                                (0.02, 0.004),
                                (0, 0.004),
                            ],
                            BLUE,
                            "body",
                        )
                    ],
                )
                h = 0.025
                from .placement import landing

                self.receiver, self.pad, self.floor = landing("bowl", mug, base, x)
                self.destination = "bowl"
                places[self.receiver.name] = self.receiver
                fixed.append(self.pad)
                goal = 0.155
                z1 = self.floor
                high = 0.14
            elif act == "rack_plate":
                asset = prop(
                    "plate",
                    (0.016, 0.15, 0.15),
                    0.155,
                    [
                        ra.Part("dish", (0, 0, 0.075), (0.016, 0.15, 0.15), WHITE, round_axis="x"),
                        ra.Part(
                            "well", (0.008, 0, 0.075), (0.002, 0.127, 0.127), BLUE, round_axis="x"
                        ),
                    ],
                )
                place(
                    ra.Asset(
                        "drying_rack",
                        (
                            ra.Part("tray", (0, 0, 0.006), (0.19, 0.184, 0.012), DARK, bevel=0.005),
                            *(
                                ra.Part(
                                    f"post_{i + 2}_{j + 1}",
                                    (i * 0.045, j * 0.045, 0.032),
                                    (0.008, 0.008, 0.04),
                                    STEEL,
                                )
                                for i in range(-2, 3)
                                for j in (-1, 1)
                            ),
                        ),
                    ),
                    goal - 0.0225,
                )
                z1 = 0.012
                h = 0.117
                high = 0.181
            elif act == "hang_ladle":
                offset = 0.022
                self.grip_n = 10.0
                asset = prop(
                    "ladle",
                    (0.064, 0.235, 0.04),
                    0.175,
                    [
                        ra.Part("shaft", (0, 0, 0.020), (0.055, 0.141, 0.04), BLUE),
                        ra.Part(
                            "scoop", (0, -0.089, 0.02), (0.061, 0.06, 0.04), STEEL, bevel=0.018
                        ),
                        *(
                            ra.Part(
                                f"side_{i + 1}",
                                (i * 0.024, 0.088, 0.02),
                                (0.008, 0.05, 0.018),
                                BLUE,
                            )
                            for i in (-1, 1)
                        ),
                        ra.Part("bridge", (0, 0.11, 0.02), (0.054, 0.008, 0.018), BLUE),
                    ],
                    compound=True,
                )
                place(
                    ra.Asset(
                        "hook",
                        (
                            ra.Part(
                                "stand", (0, 0.052, 0.025), (0.046, 0.151, 0.05), DARK, bevel=0.005
                            ),
                            ra.Part("peg", (0, 0.088, 0.088), (0.008, 0.008, 0.068), STEEL),
                        ),
                    ),
                    goal,
                )
                h = 0.022
                high = 0.167
                z1 = 0.05
            self.start = pose(x, high, yaw0)
            move(x, z0 + h, 150, yaw=yaw0)
            move(x, z0 + h, 75, True, yaw0)
            move(x, high, 200, True, yaw0)
            move(goal, high, 325, True, yaw1)
            if act != "uncover_pot":
                move(goal, z1 + h + 0.004, 200, True, yaw1)
                move(goal, z1 + h + 0.004, 75, False, yaw1)
                move(goal, high, 125, False, yaw1)
            else:
                move(goal, high, 100, True, yaw1)
        self.object = place(asset, x, z0, yaw0, name=self.item)
        if act == "separate_cups":
            place(ra.load("cortado_mug", fidelity="L0"), x - 0.064, 0, -pi / 2, name="neighbor")
        self.bodies = self.items = tuple(p.name for p in moving)
        self.places = tuple(places.values())
        self.goal = self.origin + self.axis * goal + [0, 0, z1]
        self.steps = sum(n for _, n, _ in self.moves)
        session = self.arm.connect(
            [base, support, *moving, *fixed],
            pose=dict(zip(self.model.joint_names, self.start, strict=True)),
            dt=DT,
        )
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.initial = self.world.state_dict()


def measure(st, data):
    """Score physical evidence across the trace and settled geometry at the end."""
    from .outcomes import WINDOW, _clear, _first

    action = st.action
    inverse = np.linalg.inv(body_frame(st.object.asset)[0])
    roots = data["position"][:, 0] + data["rotation"][:, 0] @ inverse[:3, 3]
    axes = data["rotation"][:, 0] @ inverse[:3, :3]
    local = (roots - st.goal) @ st.arm.base.root[:3, :3]
    rot = st.arm.base.root[:3, :3].T @ axes
    jaws = data["jaw_n"][:, 0]
    supported = data["support_n"][:, 0] > 0.1
    free = (jaws < 0.1).all(axis=1)
    held = (jaws > 0.2).all(axis=1)
    lift = roots[:, 2] - roots[0, 2]
    speed = np.linalg.norm(data["velocity"][:, 0], axis=1)
    slow = speed < 0.015
    flat = rot[:, 2, 2] > 0.94
    error = np.linalg.norm(local[:, :2], axis=1)
    final = slice(-WINDOW, None)
    close = error < 0.018
    goal = flat & close & (np.abs(local[:, 2]) < 0.002)
    push = action in ("center_pan", "slide_board")
    events = {}
    failure = None
    if push:
        events["push"] = _first((jaws > 0.1).any(axis=1))
        if events["push"] is None or lift.max() > 0.003 or lift.min() < -0.002:
            failure = "no_supported_push"
        goal &= error < 0.008
    else:
        events["grasp"] = _first(held & ~supported & (lift > 0.02))
        if events["grasp"] is None:
            failure = "no_grasped_lift"
    if action == "turn_mug":
        # The catalog handle points along negative local Y.
        goal &= -rot[:, 1, 1] > 0.97
    elif action == "separate_cups":
        other = data["position"][:, 1]
        if np.linalg.norm(other - other[0], axis=1).max() > 0.005:
            failure = "neighbor_moved"
        gap = np.linalg.norm(other[:, :2] - data["position"][:, 0, :2], axis=1)
        goal &= gap >= 0.115
    elif action == "upright_bottle":
        # Bottle axis starts along -Y. Its bottom must bear its own weight.
        goal = (-rot[:, 2, 1] > 0.985) & (abs(local[:, 2] - 0.07) < 0.003)
    elif action == "uncover_pot":
        goal = held & (lift > 0.04) & ~supported & flat
    elif action == "rack_plate":
        goal = (
            flat
            & (abs(local[:, 0]) < 0.012)
            & (abs(local[:, 1]) < 0.033)
            & (abs(local[:, 2]) < 0.002)
        )
    elif action == "hang_ladle":
        # Intersect the vertical peg axis with the plane of the handle loop.
        peg = next(p for p in st.places if p.name == "hook")
        pin = (peg.root @ [0, 0.088, 0, 1])[:3]
        center = roots + axes @ [0, 0.088, 0.02]
        normal = axes[:, :, 2]
        height = ((center - pin) * normal).sum(axis=1) / np.maximum(normal[:, 2], 0.1)
        delta = pin + height[:, None] * np.array([0.0, 0.0, 1.0]) - center
        offset = (axes.transpose(0, 2, 1) @ delta[:, :, None])[:, :, 0]
        goal = (
            flat
            & (abs(offset[:, 0]) < 0.016)
            & (abs(offset[:, 1]) < 0.014)
            & (height > 0.05)
            & (height < 0.112)
        )
    if action != "uncover_pot":
        goal &= free & supported
    events["goal"] = _first(goal & slow)
    if failure is None:
        if not (goal & slow)[final].all():
            failure = "object_off_target"
        elif data["contact_n"].max() > 0.1:
            failure = "jaw_hit_fixture"
        elif not _clear(st, data):
            failure = "scenery_overlap"
    return dict(
        passed=failure is None,
        failure=failure,
        events=events,
        peak_rise_m=float(lift.max()),
        final_delta_m=(roots[-1] - roots[0]).tolist(),
        goal_met=bool(goal[-1]),
    )
