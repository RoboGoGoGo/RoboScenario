"""Counter assembly stations and layered food for the meal demonstrations."""

from dataclasses import replace
from math import cos, sin, tau

import roboassets as ra

from . import meal_jobs as m
from .finishes import DARK, STEEL, WHITE
from .loading import scaled
from .prep import AMBER, COLORS, CORK, WOOD
from .tabletop import lid, prop

INGREDIENTS = frozenset(
    m.BASES
    + m.PATTIES
    + m.CROWNS
    + m.BISCUITS
    + m.FILLINGS
    + m.TOAST
    + m.AVOCADO
    + m.RICE
    + m.CHEESE
    + m.SLICES
    + m.COVERS
)
CRUMB = ra.Finish((242, 202, 139))
CREAM = ra.Finish((246, 226, 193))
CHOCOLATE = ra.Finish((88, 52, 35))


def make_food(key, v):
    if key in m.COVERS:
        size = (1.12, 1.16, 1.19)[v]
        cover = scaled(lid(), size)
        tint = (CORK, COLORS[v], STEEL)[v]
        parts = tuple(replace(p, finish=tint) if p.name == "disc" else p for p in cover.parts)
        return replace(cover, parts=parts), 0.038 * size
    parts = []
    scale = (0.92, 0.977, 1.01)[v]
    radius = 0.032
    height = 0.033
    shape = None

    def disk(name, r, z, h, tint):
        parts.append(ra.Part(name, (0, 0, z), (r, h), tint))

    def flecks(name, count, tint, z, r=0.026):
        for i in range(count):
            t = 2.4 * i
            d = r * ((i + 0.5) / count) ** 0.5
            parts.append(
                ra.Part(
                    f"{name}_{i}",
                    (d * cos(t), d * sin(t), z),
                    (0.0014, 0.0021, 0.0007),
                    tint,
                    bevel=0.0003,
                )
            )

    if key in m.BASES + m.TOAST:
        if key in m.BASES:
            disk("crust", radius, 0.015, 0.030, AMBER)
            disk("crumb", 0.031, 0.031, 0.004, CRUMB)
            flecks("grain", 16, CORK, height)
        else:
            shape = (0.064, 0.078, height)
            parts.extend(
                (
                    ra.Part("crust", (0, 0, 0.016), (0.064, 0.078, 0.032), WOOD, bevel=0.009),
                    ra.Part("crumb", (0, 0, 0.031), (0.057, 0.071, 0.004), CORK, bevel=0.0019),
                )
            )
            flecks("toast", 22, AMBER, height)
    elif key in m.PATTIES:
        radius = 0.028
        meat = (ra.Finish((124, 70, 45)), ra.Finish((129, 84, 51)), ra.Finish((176, 117, 83)))[v]
        disk("patty", radius, height / 2, height, meat)
        for j in range(2):
            disk(f"seared_{j}", 0.0285, 0.006 + j * 0.021, 0.005, CHOCOLATE)
        for i in range(4):
            parts.append(
                ra.Part(
                    f"grill_mark_{i}",
                    ((i - 1.5) * 0.011, 0, height),
                    (0.003, 0.042, 0.0005),
                    CHOCOLATE,
                )
            )
        flecks("seasoning", 16, CREAM, height)
    elif key in m.CROWNS:
        parts.append(
            ra.Part(
                "bun",
                (0, 0, height / 2),
                (radius, height),
                (AMBER, CORK, WOOD)[v],
                collision=False,
                profile=(
                    (0, -height / 2),
                    (0.029, -height / 2),
                    (radius, -0.013),
                    (radius, 0.002),
                    (0.028, 0.010),
                    (0.018, 0.015),
                    (0, height / 2),
                ),
            )
        )
        flecks("sesame", 22, CREAM, height, 0.016)
    elif key in m.BISCUITS:
        tint = (CORK, CHOCOLATE, WOOD)[v]
        disk("biscuit", 0.031, height / 2, height, tint)
        disk("stamp", 0.024, height - 0.001, 0.002, AMBER if v != 1 else WOOD)
        for i in range(20):
            t = tau * i / 20
            parts.append(
                ra.Part(
                    f"scallop_{i}",
                    (0.029 * cos(t), 0.029 * sin(t), height / 2),
                    (0.0035, 0.029),
                    tint,
                )
            )
        flecks("chip", 11, CHOCOLATE if v != 1 else CORK, height)
    elif key in m.FILLINGS:
        radius = 0.028
        tint = (WHITE, CREAM, CHOCOLATE)[v]
        disk("cream", radius, height / 2, height, tint)
        for j in range(2):
            disk(f"edge_{j}", 0.0286, 0.008 + j * 0.017, 0.006, tint)
    elif key in m.CHEESE:
        tint = (WHITE, CREAM, ra.Finish((239, 230, 207)))[v]
        disk("mozzarella", radius, height / 2, height, tint)
        flecks("pepper", 8, CHOCOLATE, height)
    elif key in m.SLICES:
        disk("skin", radius, height / 2, height, ra.Finish((182, 42, 29)))
        disk("flesh", 0.030, height - 0.0006, 0.0012, ra.Finish((225, 87, 68)))
        for j in range(5):
            t = tau * j / 5
            parts.append(
                ra.Part(
                    f"seed_well_{j}",
                    (0.018 * cos(t), 0.018 * sin(t), height),
                    (0.008, 0.0005),
                    ra.Finish((170, 54, 27)),
                )
            )
            for i in range(3):
                q = t + i * tau / 3
                parts.append(
                    ra.Part(
                        f"seed_{j}_{i}",
                        (
                            0.018 * cos(t) + 0.004 * cos(q),
                            0.018 * sin(t) + 0.004 * sin(q),
                            height + 0.0004,
                        ),
                        (0.0013, 0.0005),
                        CRUMB,
                    )
                )
    elif key in m.RICE:
        height = 0.047
        parts.append(ra.Part("rice", (0, 0, 0.0235), (0.063, 0.060, 0.047), WHITE, bevel=0.018))
        parts.append(
            ra.Part(
                "nori", (0, 0, 0.024), (0.023, 0.061, 0.047), ra.Finish((41, 60, 48)), bevel=0.004
            )
        )
        flecks("sesame", 24, CHOCOLATE, height, 0.023)
    elif key in m.AVOCADO:
        shape = (0.058, 0.065, height)
        for i in range(5):
            parts.append(
                ra.Part(
                    f"slice_{i}",
                    ((i - 2) * 0.011, 0, 0.016),
                    (0.013, 0.052 + 0.006 * (2 - abs(i - 2)), 0.032),
                    ra.Finish((139 + 10 * i, 189 + 6 * i, 74)),
                    bevel=0.006,
                )
            )
        flecks("pepper", 9, DARK, height - 0.0008)
    else:
        raise ValueError(key)
    return scaled(prop(key, shape or (radius, height), 0.051, parts), scale), max(
        0.017, height * 0.5 * scale
    )


STACKS = {"slider_plate", "cookie_plate", "caprese_plate", "toast_plate"}
PAIRS = {"hash_plates", "open_roll_plates"}


def board(area, x):
    h = area.tray("assembly_board", x, 0, 0.235, 0.302, WOOD, 0.006)
    return h


def assemble(area):
    from .service import piece

    v, s = area.v, area.sign
    # Keep the forearm below the wall cabinets on the far reaches.
    area.station.height = 0.128 if area.job.goal == "toast_plate" else 0.096
    kind = area.job.goal
    if kind in {"covered_lunch", "unpacked_lunch"}:
        return lunchbox(area)
    x = s * (0.117, 0.152, 0.209)[v]
    d = -s * (0.134, 0.168, 0.143)[v]
    z = board(area, s * 0.158)
    if kind in STACKS:
        if kind == "toast_plate":
            d = -0.112 if s > 0 else 0.179
        h = area.dish("serving_plate", d, 0, 1.28, color=COLORS[v])
        area.station.layers = {2: 0} if kind == "toast_plate" else {1: 0, 2: 1}
        for i, (keys, _, _) in enumerate(area.job.moves):
            if i == 1 and kind == "toast_plate":
                h2 = area.tray("spreader_rest", d - 0.148, 0, 0.078, 0.191, WHITE, 0.006)
                area.serve((s * 0.264, 0, z), (d - 0.148, 0, h2))
                continue
            y = (0.089, 0, -0.089)[i] * (1 if v == 0 else -1)
            if kind == "toast_plate":
                y = 0.073 if i == 0 else -0.073
            where = x if i == 0 else s * (0.134 if kind == "toast_plate" else 0.175)
            if kind == "toast_plate" and i == 0:
                where = s * (0.106, 0.14, 0.162)[v]
            area.serve((where, y, z), (d, 0, h))
            food, _ = piece(keys[v], v)
            h += next(p.size[-1] for p in food.parts if p.collision)
        return
    if kind in PAIRS:
        rolls = kind == "open_roll_plates"
        area.station.layers = {2: 0, 3: 1} if rolls else {1: 0, 3: 2}
        toppings = []
        for j in range(2):
            y = (2 * j - 1) * 0.073
            h = area.dish(f"plate_{j}", d, y, 1.04, color=COLORS[(v + j) % 3])
            row = y if v != 2 else -y
            first = s * (0.087, 0.093, 0.216)[v]
            other = s * (0.222, 0.226, 0.082)[v]
            area.serve((first, row, z), (d, y, h))
            base, _ = piece(area.job.moves[j if rolls else 2 * j][0][v], v)
            h += next(p.size[-1] for p in base.parts if p.collision)
            if rolls:
                toppings.append(((other, row, z), (d, y, h)))
            else:
                area.serve((other, row, z), (d, y, h))
        for source, goal in toppings:
            area.serve(source, goal)
        return
    row = 0.096
    if kind == "shared_fruit_bowl":
        row = 0.071
        h = area.dish(kind, d, 0, 1.45, bowl=True)
    elif kind == "tasting_plates":
        h = 0
    else:
        compartment = kind in {"bento_tray", "taco_tray"}
        h = area.tray(
            kind,
            d,
            0,
            0.20,
            0.301,
            COLORS[v] if compartment else STEEL if kind == "ice_tub" else WOOD,
            0.023 if kind != "grill_board" else 0.007,
        )
        if compartment:
            for i in (-1, 1):
                area.rest(
                    f"divide_{1 + i}",
                    ra.Asset(
                        "divider",
                        (
                            ra.Part(
                                "divider",
                                (0, 0, 0.015),
                                (0.188, 0.005, 0.020),
                                COLORS[v],
                                bevel=0.002,
                            ),
                        ),
                    ),
                    (d, i * 0.048),
                )
        if kind == "ice_tub":
            ice = ra.Finish((200, 230, 241), 0.13, 0.23)
            area.rest(
                "ice",
                ra.Asset(
                    "ice",
                    [
                        ra.Part(
                            f"cube_{j + 4}_{i + 1}",
                            (i * 0.073, j * 0.031, 0.016),
                            (0.021, 0.029, 0.02),
                            ice,
                            bevel=0.005,
                        )
                        for i in (-1, 1)
                        for j in range(-4, 5)
                    ],
                ),
                (d, 0),
            )
    order = (0, -1, 1) if kind in {"taco_tray", "tasting_plates"} else (-1, 0, 1)
    back_to_front = kind not in {"ice_tub", "shared_fruit_bowl"}
    if not back_to_front:
        # The wrist camera projects toward the back of the counter. Keep
        # its housing on the empty side when lifting and lowering tall cans or fruit.
        order = (1, 0, -1)
    for i, lane in enumerate(order):
        sy = (i - 1) * 0.095 * (1 if v == 0 or not back_to_front else -1)
        if kind == "tasting_plates":
            h = area.dish(f"saucer_{i}", d, lane * row, 0.75, color=COLORS[(i + v) % 3])
        sx = x if i == 0 else s * 0.164
        if kind == "ice_tub" and v == 2:
            # Keep the slender can away from the taller one and avoid a
            # diagonal sweep over the other two drinks on the first lift.
            sx = s * (0.217, 0.086, 0.207)[i]
            sy = (0.073, 0.004, -0.083)[i]
        area.serve((sx, sy, z), (d, lane * row, h))


def lunchbox(area):
    v, s = area.v, area.sign
    unpack = area.job.goal == "unpacked_lunch"
    if not unpack:
        s = -s
    x = s * (0.148, 0.16, 0.178)[v]
    y = (0.024, -0.009, -0.025)[v]
    h = container(area, "lunch_box", x, y)
    cover = (-s * 0.054, 0)
    if unpack:
        area.serve((x, y, h), cover)
    for i in range(2):
        dy = 2 * i - 1
        food = (x, y + dy * 0.042, 0.008)
        station = (-s * 0.234, dy * 0.078)
        if unpack:
            z = area.dish(f"side_dish_{i}", *station, 0.95, color=COLORS[(v + i) % 3])
            area.serve(food, (*station, z))
        else:
            area.serve((*station, 0), food)
    if not unpack:
        area.serve(cover, (x, y, h))


def container(area, name, x, y, base=0, tint=None):
    """Round lidded vessel with a real floor and four physical rim contacts."""
    v = area.v
    r = (0.095, 0.099, 0.102)[v]
    h = 0.068
    tint = tint or COLORS[v]
    parts = [
        ra.Part("floor", (0, 0, 0.004), (r, 0.008), tint),
        ra.Part(
            "rim",
            (0, 0, h / 2),
            (r, h),
            tint,
            collision=False,
            profile=(
                (r - 0.006, -h / 2),
                (r, -h / 2),
                (r, h / 2),
                (r - 0.006, h / 2),
                (r - 0.006, -h / 2),
            ),
        ),
    ]
    for i in (-1, 1):
        for j in (0, 1):
            parts.append(
                ra.Part(
                    f"wall_{i + 1}_{j}",
                    (i * (r - 0.004) * j, i * (r - 0.004) * (1 - j), h / 2),
                    (0.007, 0.068, h) if j else (0.068, 0.007, h),
                    tint,
                    visible=False,
                )
            )
    dish = area.rest(name, ra.Asset("tin", parts), (x, y, base))
    pad = replace(dish, asset=ra.Asset("tin", tuple(p for p in parts if p.collision)))
    area.wells[dish.name] = pad
    return h + base
