"""Pastry cases, molded chocolates, fruit toppings and hand-held baking tools."""

from math import cos, sin, tau

import roboassets as ra

from . import baking_jobs as b
from .assembly import CHOCOLATE, CREAM, CRUMB
from .finishes import DARK, STEEL, WHITE
from .loading import scaled
from .prep import AMBER, BERRY, COLORS, CORK, WOOD
from .surface_motion import Stroke
from .tabletop import prop

PIECES = b.LINERS + b.TRUFFLES + b.CREAMS + b.BERRIES + b.KIWI + b.BUTTER + b.BRUSHES + b.SMOOTHERS
CAKE_HEIGHTS = {"loaf_pan": 0.006, "strudel": 0.047, "frosted_cake": 0.058}


def sweet(key, v):
    parts = []
    r, h = 0.029, 0.048
    size = (0.915, 0.965, 1.01)[v]
    color = COLORS[v]
    mass = 0.047
    shape = None

    def disk(name, r, z, d, c):
        parts.append(ra.Part(name, (0, 0, z), (r, d), c))

    if key in b.LINERS:
        mass = 0.032
        r = 0.031
        disk("paper_bottom", 0.026, 0.001, 0.002, color)
        count = 22 + v * 4
        for i in range(count):
            t = tau * i / count
            parts.append(
                ra.Part(
                    f"pleat_{i}",
                    (0.027 * cos(t), 0.027 * sin(t), h / 2),
                    (0.004, h),
                    color if i % 2 else WHITE,
                )
            )
    elif key in b.TRUFFLES + b.CREAMS:
        h = 0.037
        is_round = key in b.TRUFFLES
        tint = (
            (CHOCOLATE, ra.Finish((128, 66, 38)), ra.Finish((72, 39, 28)))[v] if is_round else CREAM
        )
        if is_round:
            parts.append(
                ra.Part(
                    "bonbon",
                    (0, 0, h / 2),
                    (r, h),
                    tint,
                    collision=False,
                    profile=(
                        (0, -h / 2),
                        (0.022, -h / 2),
                        (r, -0.006),
                        (r, 0.006),
                        (0.023, 0.015),
                        (0.013, h / 2),
                        (0, h / 2),
                    ),
                )
            )
        else:
            shape = (0.054, 0.051, h)
            parts.append(ra.Part("ganache", (0, 0, h / 2), shape, tint, bevel=0.012))
        for i in (-1, 0, 1):
            parts.append(
                ra.Part(
                    f"drizzle_{1 + i}",
                    (0, i * 0.008, h),
                    (0.027, 0.002, 0.0016),
                    CREAM if is_round else CHOCOLATE,
                    bevel=0.0007,
                )
            )
    elif key in b.BERRIES:
        r = 0.026
        h = 0.045
        parts.append(
            ra.Part(
                "berry",
                (0, 0, h / 2),
                (r, h),
                ra.Finish((189, 30 + 6 * v, 40)),
                collision=False,
                profile=(
                    (0, -h / 2),
                    (0.017, -h / 2),
                    (0.025, -0.015),
                    (r, -0.007),
                    (0.019, 0.009),
                    (0.008, 0.021),
                    (0, h / 2),
                ),
            )
        )
        for i in range(30):
            t = i * 2.4
            z = 0.011 + 0.028 * ((i % 7) / 6)
            rr = min(0.025, 0.026 - max(z - 0.015, 0) * 0.56)
            parts.append(ra.Part(f"seed_{i}", (rr * cos(t), rr * sin(t), z), (0.001, 0.002), CRUMB))
    elif key in b.KIWI:
        h = 0.032
        disk("skin", r, h / 2, h, CORK)
        disk("flesh", 0.028, h - 0.0005, 0.001, ra.Finish((150 + 14 * v, 187, 73)))
        disk("core", 0.012, h, 0.0005, CREAM)
        for i in range(17):
            t = tau * i / 17
            parts.append(
                ra.Part(
                    f"pip_{i}", (0.017 * cos(t), 0.017 * sin(t), h + 0.0002), (0.0011, 0.0008), DARK
                )
            )
    elif key in b.BUTTER:
        h = 0.079
        shape = (0.041, 0.048, h)
        parts.extend(
            (
                ra.Part("butter", (0, 0, 0.0395), shape, ra.Finish((247, 217, 123)), bevel=0.003),
                ra.Part("wrapper", (0, 0, 0.049), (0.042, 0.049, 0.059), WHITE, bevel=0.002),
                ra.Part("band", (0, 0, 0.058), (0.0423, 0.0493, 0.014), color, bevel=0.002),
            )
        )
    elif key in b.BRUSHES + b.SMOOTHERS:
        # A short, wide grip keeps the brush upright during reversals.
        h = 0.066
        r = 0.028
        disk("grip", r, 0.046, 0.040, color)
        disk("knob", r - 0.002, h, 0.002, STEEL)
        disk("collar", r, 0.031, 0.012, STEEL)
        if key in b.BRUSHES:
            for i in range(10):
                parts.append(
                    ra.Part(
                        f"brush_{i}",
                        ((i - 4.5) * 0.0053, 0, 0.013),
                        (0.004, 0.026, 0.026),
                        CORK,
                        bevel=0.001,
                    )
                )
        else:
            disk("stem", 0.012, 0.017, 0.024, STEEL)
            disk("foot", 0.027, 0.004, 0.008, WHITE)
    else:
        raise ValueError(key)
    return scaled(prop(key, shape or (r, h), mass, parts), size), max(0.017, h * 0.5 * size)


def baking_surface(area):
    job = area.job
    v, s = area.v, area.sign
    h = CAKE_HEIGHTS[job.goal]
    if job.goal == "loaf_pan":
        area.tray(job.goal, 0, 0, 0.181, 0.265, STEEL, 0.023)
    elif job.goal == "strudel":
        parts = [
            ra.Part("sheet", (0, 0, 0.003), (0.214, 0.266, 0.006), STEEL, bevel=0.002),
            ra.Part("crust", (0, 0, 0.0265), (0.142, 0.222, 0.041), AMBER, bevel=0.014),
        ]
        for i in range(6):
            parts.append(
                ra.Part(
                    f"score_{i}",
                    (0, (i - 2.5) * 0.032, h),
                    (0.092, 0.006, 0.0006),
                    CORK,
                    bevel=0.0002,
                    collision=False,
                )
            )
        area.rest(job.goal, ra.Asset(job.goal, parts), (0, 0))
    else:
        parts = [ra.Part("plate", (0, 0, 0.003), (0.121, 0.006), COLORS[v])]
        parts.extend(
            (
                ra.Part("sponge", (0, 0, 0.027), (0.107, 0.042), CORK),
                ra.Part("frosting", (0, 0, 0.053), (0.107, 0.010), (CREAM, BERRY, CHOCOLATE)[v]),
            )
        )
        area.rest(job.goal, ra.Asset(job.goal, parts), (0, 0))
    tray = -s * (0.210, 0.201, 0.218)[v]
    area.tray("tool_rest", tray, 0, 0.119, 0.168, WHITE, 0.009)
    operation = Stroke(job.name, area.point(0, 0, h), area.base.root[:3, :3], s)
    area.serve(
        (s * (0.167, 0.202, 0.219)[v], (0.054, -0.049, -0.017)[v]),
        (tray, 0, 0.006),
        process=operation,
    )


def muffin_pan(area, x, rows):
    # Shallow individual wells with room for the finger pads at release.
    parts = [ra.Part("pan", (0, 0, 0.004), (0.153, 0.296, 0.008), STEEL, bevel=0.003)]
    for j, y in enumerate(rows):
        parts.append(ra.Part(f"bottom_{j}", (0, y, 0.0085), (0.045, 0.001), DARK))
        for i in range(32):
            t = tau * i / 32
            parts.append(
                ra.Part(
                    f"rim_{j}_{i}",
                    (0.046 * cos(t), y + 0.046 * sin(t), 0.011),
                    (0.0047, 0.009),
                    STEEL,
                    collision=False,
                )
            )
    area.rest("muffin_pan", ra.Asset("muffin_pan", parts), (x, 0))
    return 0.009


def bake(area):
    k = area.job.goal
    if k in CAKE_HEIGHTS:
        return baking_surface(area)
    s, v = area.sign, area.v
    x = s * (0.115, 0.164, 0.207)[v]
    d = -s * (0.157, 0.169, 0.144)[v]
    order = 1 if v == 0 else -1
    if k == "muffin_pan":
        rows = (-0.097, 0, 0.097)
        z = muffin_pan(area, d, rows)
        for i, y in enumerate(rows):
            area.serve((x if not i else s * 0.165, order * y), (d, y, z))
    elif k == "muffin_rack":
        x = s * (0.114, 0.152, 0.206)[v]
        h = muffin_pan(area, x, (-0.068, 0.068))
        z = area.fixture("cooling_rack", d, 0)
        for side in (-1, 1):
            area.serve((x, side * 0.068, h), (d - side * 0.045, side * 0.044, z))
    elif k == "bonbon_box":
        area.tray("candy_board", s * 0.156, 0, 0.255, 0.263, WOOD, 0.006)
        area.tray(k, d, 0, 0.237, 0.216, AMBER, 0.015)
        for j in range(2):
            area.rest(
                f"partition_{j}",
                ra.Asset(
                    "partition",
                    (
                        ra.Part(
                            "strip",
                            (0, 0, 0.011),
                            (0.226, 0.004, 0.01) if j else (0.004, 0.201, 0.01),
                            CREAM,
                        ),
                    ),
                ),
                (d, 0),
            )
        for i, (col, row) in enumerate(((1, -1), (-1, -1), (1, 1), (-1, 1))):
            stock = s * 0.153 + col * (0.066 if v != 2 else -0.066)
            area.serve((stock, row * order * 0.069, 0.006), (d + col * 0.056, row * 0.052, 0.006))
    elif k == "fruit_tart":
        parts = [
            ra.Part("platter", (0, 0, 0.004), (0.118, 0.008), WHITE),
            ra.Part("pastry", (0, 0, 0.020), (0.107, 0.024), CORK),
            ra.Part("custard", (0, 0, 0.035), (0.099, 0.006), CREAM),
        ]
        for i in range(45):
            t = tau * i / 45
            parts.append(
                ra.Part(
                    f"scallop_{i}", (0.103 * cos(t), 0.103 * sin(t), 0.025), (0.0075, 0.026), CRUMB
                )
            )
        area.rest(k, ra.Asset(k, parts), (d, 0))
        for i, (dx, y) in enumerate(((0, -0.058), (0.051, 0.036), (-0.051, 0.036))):
            area.serve((x if not i else s * 0.165, (i - 1) * order * 0.092), (d + dx, y, 0.038))
    elif k == "drink_tray":
        z = area.fixture("cooling_rack", x, 0)
        area.tray(k, d, 0, 0.246, 0.275, CORK, 0.012)
        for i, row in enumerate((-0.067, 0.067)):
            parts = (
                ra.Part("glass", (0, 0, 0.043), (0.034, 0.086), COLORS[v]),
                ra.Part("drink", (0, 0, 0.086), (0.030, 0.001), CHOCOLATE if i else AMBER),
            )
            area.rest(f"drink_{i}", ra.Asset("drink", parts), (d - s * 0.060, row, 0.006))
            area.serve((x, row, z), (d + s * 0.055, row, 0.006))
    else:
        raise ValueError(k)
