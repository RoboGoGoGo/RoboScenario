"""Countertop fixtures, contrasting commands and a six-axis joint feedback teacher."""

import numpy as np
import roboassets as ra
from robophysics.arm import dynamics

from ..asset_arm import fixed_arm

DT = 0.004
TRAVEL = 0.145
ANGLE = 1.12
STROKE = 0.018
HOME = (0.20, -0.07, 0.20)
COLORS = {"red": (204, 50, 43), "green": (30, 162, 97)}
BLUE = (37, 121, 206)
GOLD = (249, 175, 42)
STEEL = (126, 143, 153)
LIGHT = (232, 226, 207)

# Commands define resets separately from their motion programs.
TASKS = {
    "lift": "Lift the {item} carton and keep it raised.",
    "place": "Place the {item} carton on the yellow mat.",
    "pack": "Put the {item} carton in the blue bin.",
    "unpack": "Take the {item} carton out of the blue bin and put it on the yellow mat.",
    "stow": "Put the {item} carton into the open drawer.",
    "retrieve": "Take the {item} carton out of the drawer and put it on the yellow mat.",
    "open": "Open the drawer.",
    "close": "Close the drawer.",
    "cabinet": "Open the cabinet door.",
    "press": "Press the yellow appliance button.",
    "store": "Open the drawer, put the {item} carton inside and close it.",
    "sort": "Put the {item} carton in the blue bin, then put the other carton in the drawer.",
    "return": "Put the {item} carton in the blue bin, then return it to its starting place.",
    "hold": "Keep the arm still and leave everything in place.",
}
COMPOSITE = ("store", "sort", "return")


def ik(x, y, z):
    """Vertical wrist, jaws parallel to X. Coordinates refer to pad midpoint above counter."""
    x += 0.315
    y -= 0.06
    z -= 0.066
    r2 = x * x + y * y - 0.0465**2
    cosine = (r2 + z * z - 0.375**2 - 0.49**2) / (2 * 0.375 * 0.49)
    if r2 <= 0 or not -1 <= cosine <= 1:
        raise ValueError("Unreachable kitchen waypoint")
    r = np.sqrt(r2)
    waist = np.arctan2(y, x) + np.arctan2(0.0465, r)
    d = np.arccos(cosine)
    a = np.pi / 2 - np.arctan2(z, r) - np.arctan2(0.49 * np.sin(d), 0.375 + 0.49 * cosine)
    b = d - np.pi / 2
    return np.array([waist, a, b, 0, -a - b, -waist, 0.0, 0.0])


def box(name, xyz, size, color, link="fixed", mass=0.0):
    return ra.Part(name, xyz, size, ra.Finish(color), link=link, mass=mass, friction=0.75)


def tray(drawer):
    link = "slide" if drawer else "fixed"
    color = STEEL if drawer else BLUE
    parts = []

    def add(name, pos, size, rgb=color):
        parts.append(box(name, pos, size, rgb, link, 0.06 if drawer else 0.0))

    add("floor", (0, 0, 0.003), (0.148, 0.148, 0.006))
    for i, sign in enumerate((-1, 1)):
        add(f"side{i}", (0.070 * sign, 0, 0.023), (0.008, 0.148, 0.034))
        add(f"end{i}", (0, 0.070 * sign, 0.023), (0.132, 0.008, 0.034))
    if not drawer:
        return ra.Asset("bin", tuple(parts))
    add("pull", (0, -0.11, 0.022), (0.022, 0.072, 0.021))
    add("knob", (0, -0.146, 0.055), (0.026, 0.022, 0.080), GOLD)
    for i, sign in enumerate((-1, 1)):
        parts.append(box(f"rail{i}", (sign * 0.084, -0.06, 0.025), (0.012, 0.29, 0.05), LIGHT))
    parts.append(box("housing", (0, 0, 0.112), (0.18, 0.164, 0.012), LIGHT))
    joint = ra.Joint(link, (0, -1, 0), TRAVEL, (0, -0.146, 0.075), damping=3.0, resistance=0.18)
    return ra.Asset("drawer", tuple(parts), (joint,))


def appliance():
    key = box("key", (0, 0, 0.064), (0.038, 0.028, 0.042), GOLD, "button", 0.08)
    case = box("case", (0, 0.072, 0.06), (0.15, 0.078, 0.12), STEEL)
    return ra.Asset(
        "appliance",
        (key, case),
        (ra.Joint("button", (0, 1, 0), STROKE, (0, 0, 0.064), resistance=0.2),),
    )


def cabinet():
    panel = box("panel", (0.092, 0, 0.054), (0.184, 0.012, 0.104), STEEL, "hinge", 0.18)
    stem = box("stem", (0.16, -0.023, 0.078), (0.018, 0.034, 0.018), GOLD, "hinge", 0.02)
    knob = box("knob", (0.16, -0.046, 0.112), (0.022, 0.020, 0.086), GOLD, "hinge", 0.04)
    back = box("back", (0.092, 0.14, 0.06), (0.19, 0.012, 0.12), LIGHT)
    shelf = box("shelf", (0.092, 0.073, 0.005), (0.19, 0.12, 0.01), LIGHT)
    hinge = ra.Joint(
        "hinge",
        (0, 0, -1),
        ANGLE,
        (0.16, -0.046, 0.135),
        pivot=(0, 0, 0),
        damping=0.035,
        resistance=0.008,
    )
    return ra.Asset("cabinet", (panel, stem, knob, back, shelf), (hinge,))


class Station:
    def __init__(self, seed, task, item="red"):
        if (
            type(seed) is not int
            or not 0 <= seed < 2**32
            or task not in TASKS
            or item not in COLORS
        ):
            raise ValueError("Expected a uint32 seed, kitchen task and carton color")
        self.seed, self.task, self.item = seed, task, item
        self.other = "green" if item == "red" else "red"
        self.instruction = TASKS[task].format(item=item)
        self.table = ra.Place("counter", ra.load("table"))
        self.height = float(self.table.bounds[1, 2])
        self.arm = fixed_arm("six_axis_robot", center=(0, 0, self.height))
        rng = np.random.default_rng(seed)

        def xy(x, y):
            return tuple((rng.uniform(-0.018, 0.018, 2) + [x, y]).tolist())

        left, right = xy(0.115, -0.214), xy(0.303, -0.214)
        self.pick = dict(
            zip(COLORS, (left, right) if rng.integers(2) else (right, left), strict=True)
        )
        self.bin = xy(0.10, 0.052)
        self.drawer = xy(0.32, 0.052)
        self.mat = self.bin
        self.fixture = None
        self.travel = 0.0
        self.opened = task in ("close", "retrieve", "sort", "stow")
        places = [self.table, self.arm.base]

        def install(name, asset, location):
            places.append(ra.Place(name, asset, (*location, self.height)))

        if task == "press":
            install("device", appliance(), self.drawer)
            self.fixture, self.travel = "device.button", STROKE
        elif task == "cabinet":
            self.pivot = (self.drawer[0] - 0.16, self.drawer[1] + 0.123)
            install("device", cabinet(), self.pivot)
            self.fixture, self.travel = "device.hinge", ANGLE
        else:
            install("blue", tray(False), self.bin)
            x, y = self.drawer
            install("device", tray(True), (x, y + TRAVEL))
            self.fixture, self.travel = "device.slide", TRAVEL
        if task in ("unpack", "retrieve"):
            self.mat = self.pick[item]
            self.pick[item] = self.bin if task == "unpack" else self.drawer
        elif task == "place":
            self.mat = xy(0.105, 0.244)
        if task in ("unpack", "retrieve", "place"):
            install(
                "mat",
                ra.Asset("mat", (box("surface", (0, 0, 0.001), (0.115, 0.115, 0.002), GOLD),)),
                self.mat,
            )
        # Geometry and mass vary with the layout, independent of the requested goal.
        self.start = {}
        for color, rgb in COLORS.items():
            z = 0.006 if task in ("unpack", "retrieve") and color == item else 0.0
            xyz = (*self.pick[color], self.height + z)
            self.start[color] = (*self.pick[color], z)
            width = float(rng.uniform(0.036, 0.040))
            mass = float(rng.uniform(0.045, 0.065))
            carton = ra.Asset(
                "carton", (box("pack", (0, 0, 0.027), (width, 0.038, 0.054), rgb, "body", mass),)
            )
            places.append(ra.Place(color, carton, xyz))
        self.places = places
        self.model = self.arm.physics
        pose = dict(zip(self.model.joint_names, ik(*HOME), strict=True))
        session = self.arm.connect(places, pose=pose, dt=DT, iterations=16)
        self.world = session.world
        self.contact_parts = session.contact_parts
        self.joint_key = self.world.key(self.fixture, "q")
        self.initial = self.world.state_dict()
        if self.opened:
            self.initial["state"][self.joint_key] = TRAVEL
            self.world.restore(self.initial)
        self.moves = []
        self._plan()

    def move(self, pos, steps, grip=False):
        q = ik(*pos)
        q[-2:] = 0.027 if grip else 0.0
        if not ((q >= self.model.limits[:, 0]) & (q <= self.model.limits[:, 1])).all():
            raise ValueError("Kitchen waypoint exceeds joint limits")
        self.moves.append((q, steps, grip))

    def transfer(self, source, target):
        x, y, z = source
        self.move((x, y, 0.17), 200)
        self.move((x, y, z + 0.028), 150)
        self.move((x, y, z + 0.028), 100, True)
        self.move((x, y, 0.17), 150, True)
        if target is None:
            self.move((x, y, 0.17), 100, True)
            return
        x, y, z = target
        self.move((x, y, 0.17), 225, True)
        self.move((x, y, z + 0.031), 150, True)
        self.move((x, y, z + 0.031), 100)
        self.move((x, y, 0.17), 150)
        self.move((x, y, 0.17), 50)

    def push(self, x, start, end, z):
        # One open finger contacts the handle. Retract horizontally before lifting.
        x += 0.042
        self.move((x, start, 0.18), 200)
        self.move((x, start, z), 125)
        self.move((x, end, z), 200)
        back = end + np.sign(start - end) * 0.028
        self.move((x, back, z), 75)
        self.move((x, back, 0.18), 125)
        self.move((x, back, 0.18), 50)

    def slide(self, opening):
        x, y = self.drawer
        y -= 0.146
        if opening:
            self.push(x, y + TRAVEL + 0.034, y + 0.019, 0.075)
        else:
            self.push(x, y - 0.034, y + TRAVEL - 0.019, 0.075)

    def _plan(self):
        task = self.task
        if task == "hold":
            self.move(HOME, 700)
        elif task in ("open", "close"):
            self.slide(task == "open")
        elif task == "press":
            x, y = self.drawer
            self.push(x, y - 0.044, y + STROKE - 0.023, 0.064)
        elif task == "cabinet":
            x, y = self.pivot
            self.move((x + 0.202, y - 0.014, 0.20), 175)
            self.move((x + 0.202, y - 0.014, 0.133), 100)
            for theta in np.linspace(0, ANGLE, 12):
                c, s = np.cos(theta), np.sin(theta)
                end = (x + 0.042 + 0.16 * c - 0.027 * s, y - 0.16 * s - 0.027 * c)
                self.move((*end, 0.133), 50)
            self.move((*end, 0.20), 100)
        else:
            if task == "store":
                self.slide(True)
            target = {
                "lift": None,
                "place": (*self.mat, 0.002),
                "unpack": (*self.mat, 0.002),
                "retrieve": (*self.mat, 0.002),
                "store": (*self.drawer, 0.006),
                "stow": (*self.drawer, 0.006),
            }.get(task, (*self.bin, 0.006))
            self.transfer(self.start[self.item], target)
            if task == "store":
                self.slide(False)
            if task == "sort":
                self.transfer(self.start[self.other], (*self.drawer, 0.006))
            if task == "return":
                self.transfer((*self.bin, 0.006), self.start[self.item])

    @property
    def steps(self):
        return sum(n for _, n, _ in self.moves)

    def teacher(self, grip_n, stationary=False):
        start = ik(*HOME)
        for end, n, grasp in [(start, self.steps, False)] if stationary else self.moves:
            for i in range(1, n + 1):
                u = i / n
                ref = start + (end - start) * (u**3 * (10 - 15 * u + 6 * u * u))
                rate = (end - start) * (30 * u * u * (1 - u) ** 2 / (n * DT))
                state = self.world.observe()
                q, v = state["arm.q"], state["arm.v"]
                mass, bias, *_ = dynamics(self.model.arm, q, v)
                effort = bias + mass @ (85**2 * (ref - q) + 170 * (rate - v))
                if grasp:
                    effort[-2:] = np.minimum(grip_n, effort[-2:])
                yield np.clip(effort, -self.model.effort, self.model.effort)
            start = end
