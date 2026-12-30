"""Worktop sequences with one physical body, even across multiple grasps."""

from dataclasses import replace
from math import pi

import roboassets as ra

from .finishes import DARK, STEEL, WHITE
from .prep import COLORS, CORK, WOOD
from .tabletop import pan


def expand(visits, loads):
    """Plan another approach to each previously released body at its own last target."""
    current = [p for p, _, _ in loads]
    result = []
    for i, goal in visits:
        result.append((current[i], goal, loads[i][2]))
        current[i] = replace(current[i], center=tuple(goal))
    return result


class Transfers:
    def __init__(self, area):
        self.area = area
        self.order = area.job.order
        self.visits = area.station.visits = []

    def put(self, source, goal):
        i = self.order[len(self.visits)]
        first = self.order.index(i) == len(self.visits)
        if first:
            if source is None:
                raise ValueError("Missing initial placement")
            self.area.serve(source, goal)
        else:
            if source is not None:
                raise ValueError("Do not spawn a second copy when regrasping")
            self.area.loaded += 1
        self.visits.append((i, self.area.point(*goal)))

    def move(self, goal):
        self.put(None, goal)


def arrange(area):
    v, s = area.v, area.sign
    x = s * (0.163, 0.199, 0.217)[v]
    d = -s * (0.195, 0.171, 0.189)[v]
    y = (0.059, -0.054, -0.016)[v]
    kind = area.job.goal
    legs = Transfers(area)
    put, move = legs.put, legs.move
    from .covered_jobs import COVERED

    if area.job in COVERED:
        from .covered_service import under_lid

        return under_lid(area, legs)
    if kind in {"weighed_citrus", "weighed_rolls"}:
        h = area.fixture("scale", 0, 0)
        if kind == "weighed_citrus":
            z = area.fixture("produce_basket", d, 0)
            put((x, y), (0, 0, h))
            move((d, -y * 0.6, z))
        else:
            z = area.tray("roll_tray", d, 0, 0.146, 0.267, COLORS[v], 0.013)
            for i in (-1, 1):
                put((x, i * (0.061 if v != 2 else 0.093)), (0, 0, h))
                move((d, i * 0.062, z))
    elif kind == "bakery_box":
        z = area.tray(kind, d, 0, 0.146, 0.259, COLORS[v], 0.014)
        # Leave a free hand while the muffin sits on the cooling grid.
        h = area.fixture("cooling_rack", 0, 0)
        board = area.tray("sheet", x, 0, 0.119, 0.238, STEEL, 0.009)
        y = 0.062 if v != 2 else -0.062
        put((x, y, board), (0, 0, h))
        put((x, -y, board), (d, -0.060, z))
        move((d, 0.060, z))
    elif kind == "resting_board":
        # A skillet resting on a cork pad. Its well is the physical support.
        pan_x = s * (0.162, 0.197, 0.209)[v]
        pan_y = (-0.073, -0.058, -0.071)[v]
        h = area.fixture("trivet", pan_x, pan_y)
        frying_pan = pan()
        shell = ra.Part("support", (0, 0, 0.022), (0.085, 0.044), DARK, visible=False)
        body = ra.Asset(
            "skillet",
            (shell, *(replace(p, mass=0, link="fixed") for p in frying_pan.parts if p.visible)),
        )
        # Keep the handle inside the worktop edge, clear of the plate.
        obj = area.rest("skillet", body, (pan_x, pan_y, h))
        obj = replace(obj, yaw=obj.yaw + pi)
        area.places["skillet"] = area.fixed[-1] = obj
        z = area.dish("dinner_plate", d, 0, 1.81, color=WHITE)
        rest = area.tray(kind, 0, -0.062, 0.128, 0.129, WOOD, 0.006)
        put((pan_x, pan_y, h + 0.044), (0, -0.062, rest))
        put((0, 0.077), (d, -0.048, z))
        move((d, 0.048, z))
    elif kind == "breakfast_swap":
        a = area.dish("egg_plate", x, y, 1.10, color=WHITE)
        b = area.dish("roll_plate", -x, -y, 1.10, color=COLORS[v])
        z = area.dish("spare", 0, 0, 0.97, color=COLORS[(v + 1) % 3])
        put((x, y, a), (0, 0, z))
        put((-x, -y, b), (x, y, a))
        move((-x, -y, b))
    elif kind == "bento_order":
        z = area.tray("bento", x, 0, 0.144, 0.294, COLORS[v], 0.014)
        for i in (-1, 1):
            area.rest(
                f"partition_{i + 1}",
                ra.Asset("divider", (ra.Part("rail", (0, 0, 0.010), (0.133, 0.004, 0.011), CORK),)),
                (x, 0.047 * i),
            )
        # Keep the waiting rice visible while moving the other portions.
        y = (0.059, 0.076, 0.07)[v]
        d = -s * (0.195, 0.171, 0.127)[v]
        h = area.dish("spare", d, y, 1.13)
        put((x, -0.093, z), (d, y, h))
        put((x, 0, z), (x, -0.093, z))
        put((x, 0.093, z), (x, 0, z))
        move((x, 0.093, z))
    else:
        raise ValueError(kind)
