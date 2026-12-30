"""Continuous place setting and tray service. Positions are in the parked base frame."""

from math import cos, sin, tau

import roboassets as ra

from . import service_jobs as a
from .counter_service import _plate, _saucer, _tableware, _well
from .finishes import BLUE, STEEL, WHITE
from .home import _tool
from .jobs import BAKES, BOTTLES, CANS, CUPS, DESSERT, EGGS, SAUCES, SPICES, SWEET, TINS
from .loading import scaled
from .pantry import _package
from .prep import COLORS, CORK, FOOD, SAGE, WOOD, _fixture, _food, _tray
from .tabletop import prop


def flatware(key, v):
    """A raised ergonomic handle joins a fork head or a rounded spreading blade."""
    size = (0.9, 0.97, 1.03)[v]
    parts = [
        ra.Part(
            "handle", (0, 0.026, 0.016), (0.026, 0.114, 0.032), (WOOD, BLUE, SAGE)[v], bevel=0.011
        ),
        ra.Part("collar", (0, -0.031, 0.016), (0.022, 0.009, 0.022), STEEL, bevel=0.004),
        ra.Part("neck", (0, -0.041, 0.014), (0.012, 0.024, 0.012), STEEL, bevel=0.004),
    ]
    if key in a.FORKS:
        count = (3, 4, 4)[v]
        parts.append(
            ra.Part("shoulder", (0, -0.055, 0.010), (0.024, 0.017, 0.007), STEEL, bevel=0.003)
        )
        for t in range(count):
            parts.append(
                ra.Part(
                    f"tine_{t}",
                    ((t - (count - 1) / 2) * 0.006, -0.075, 0.012),
                    (0.003, 0.03, 0.004),
                    STEEL,
                    bevel=0.0013,
                )
            )
    else:
        parts.append(
            ra.Part(
                "blade",
                (-0.003, -0.066, 0.011),
                ((0.020, 0.023, 0.025)[v], 0.049, 0.005),
                STEEL,
                bevel=0.0024,
            )
        )
        parts.append(ra.Part("tip", (-0.003, -0.088, 0.011), (0.010, 0.005), STEEL))
    return scaled(prop(key, (0.026, 0.169, 0.032), 0.061, parts), size), 0.016 * size


def bread(key, v):
    r, h = ((0.030, 0.048), (0.032, 0.042), (0.028, 0.050))[v]
    finish = ra.Finish(((214, 134, 49), (188, 113, 54), (141, 74, 33))[v])
    parts = [
        ra.Part(
            "crust",
            (0, 0, 0.5 * h),
            (r, h),
            finish,
            collision=False,
            profile=(
                (0, -0.5 * h),
                (0.79 * r, -0.5 * h),
                (r, -0.25 * h),
                (r, 0.11 * h),
                (0.91 * r, 0.29 * h),
                (0.67 * r, 0.43 * h),
                (0.32 * r, 0.49 * h),
                (0, 0.5 * h),
            ),
        )
    ]
    if v == 1:
        for i in range(16):
            f = tau * i / 16
            parts.append(
                ra.Part(
                    f"seed_{i}",
                    (0.012 * sin(f), 0.012 * cos(f), 0.98 * h),
                    (0.002, 0.004, 0.0015),
                    CORK,
                    bevel=0.0007,
                )
            )
    else:
        for i in (-1, 1):
            parts.append(
                ra.Part(
                    f"score_{i + 1}",
                    (i * 0.007, 0, 0.977 * h),
                    (0.003, 0.022, 0.002),
                    CORK,
                    bevel=0.0009,
                )
            )
    return prop(key, (r, h), 0.044, parts), h * 0.48


def piece(key, v):
    from .banquet_jobs import GREEN_DIP, RED_DIP, WAFFLES, WHITE_DIP
    from .procedure_jobs import PARERS, SOAP
    from .range_jobs import POT_COVERS

    if key in RED_DIP + GREEN_DIP + WHITE_DIP + WAFFLES:
        from .banquet import snack

        return snack(key, v)

    if key in POT_COVERS:
        from .range_service import pot_cover

        return pot_cover(v)
    if key in PARERS + SOAP:
        from .sink_service import accessory

        return accessory(key, v)
    if key in a.FORKS + a.KNIVES:
        return flatware(key, v)
    if key in a.ROLLS:
        return bread(key, v)
    if key in a.DISHES:
        q = (0.91, 0.96, 1)[v]
        return _tableware(_plate(), v, q), 0.019 * q
    if key in a.TOMATOES:
        fruit, grip = _food("salad_tomato", v)
        return fruit, grip
    if key == "key_lime" or key in FOOD or key in EGGS + BAKES + DESSERT:
        return _food(key, v)
    if key in a.SALT:
        return _package("salt", v)
    if key in a.CREAM + a.SUGAR + a.PEPPER + CUPS + BOTTLES + CANS + SPICES + SWEET + SAUCES + TINS:
        return _package(key, v)
    if key in a.BRUSHES + a.SPOONS + a.SPONGES + a.TONGS + a.NAPKINS:
        return _tool(key, v)
    from .bakery import PIECES, sweet

    if key in PIECES:
        return sweet(key, v)

    from .surface_jobs import CLOTHS, POLISH, SCRUBS

    if key in CLOTHS + POLISH + SCRUBS:
        from .surfaces import pad

        return pad(key, v)
    from .assembly import INGREDIENTS, make_food

    if key in INGREDIENTS:
        return make_food(key, v)
    from .cookware import kitchen_piece

    return kitchen_piece(key, v)


class Area:
    def __init__(self, st, job, places, base, point, rest, carry, fixed, v, sign):
        self.job, self.places, self.base = job, places, base
        self.point, self.rest, self.carry = point, rest, carry
        self.fixed, self.v, self.sign = fixed, v, sign
        self.wells = st.contact_wells = {}
        self.station = st
        self.item = st.item
        self.processes = st.processes = {}
        self.x = sign * (0.122, 0.158, 0.196)[v]
        self.dest = -sign * (0.142, 0.166, 0.133)[v]
        self.y = (0.037, -0.044, -0.014)[v]
        self.loaded = 0

    def dish(self, name, x, y, scale=1, *, bowl=False, color=WHITE, z=0):
        obj = ra.load("bowl", fidelity="L1") if bowl else _saucer(color)
        dish = ra.Place(name, scaled(obj, scale), tuple(self.point(x, y, z)), self.base.yaw)
        self.places[name] = dish
        pad = _well(dish)
        self.wells[name] = pad
        self.fixed.append(pad)
        return pad.asset.parts[0].size[-1]

    def tray(self, name, x, y, w, d, tint=WOOD, lip=0.014):
        self.rest(name, _tray(name, w, d, tint, lip), (x, y))
        return 0.006

    def fixture(self, name, x, y):
        obj, h = _fixture(name, self.v)
        self.rest(name, obj, (x, y))
        return h

    def serve(self, source, goal, *, process=None):
        i = self.loaded
        keys = self.job.moves[i][0]
        key = self.item if i == 0 else keys[self.v]
        if key not in keys:
            raise ValueError("Unsupported workpiece")
        if self.station.action == "wash_tomato" and key in self.station.design.get(
            "ingredients", {}
        ):
            from .ingredients import rinsing

            obj, grip = rinsing(self.station, key)
        else:
            obj, grip = piece(key, self.v)
        if self.job.goal in {"work_strip", "cutting_board"}:
            grip = 0.018
        if self.job.goal == "ice_tub":
            obj, _ = piece(key, CANS.index(key))
            grip = next(p for p in obj.parts if p.collision).center[2]
        if self.job.goal == "caprese_plate" and i == 2:
            # Use the smaller slice from the tapered end of the tomato on top.
            obj = scaled(obj, 0.88)
        if self.job.site == "sink":
            # Keep the produce centered between the pads through each
            # reversal. Larger apples need clearance on both sides.
            if key == "apple":
                obj = scaled(obj, 0.925)
            if key == "coffee_tumbler":
                from .washing import handleless_cup

                obj = handleless_cup(key)
            if key in {"pear", "apple", "coffee_tumbler"}:
                grip = next(p for p in obj.parts if p.collision).center[2]
            grip = max(grip, 0.017)
        name = key if i == 0 else f"next_{i}_{key}"
        if process is not None:
            self.processes[name] = process
        self.carry(name, obj, source, goal, grip)
        self.loaded += 1


def arrange_service(st, job, places, base, point, rest, carry, fixed, v, sign):
    area = Area(st, job, places, base, point, rest, carry, fixed, v, sign)
    from .banquet_jobs import BANQUET
    from .procedure_jobs import WASH_SERVICE
    from .range_jobs import STOVETOP
    from .sequence_jobs import Sequence
    from .surface_jobs import CLEANING

    if isinstance(job, Sequence):
        from .sequences import arrange

        arrange(area)
    elif job in BANQUET:
        from .banquet import serve

        serve(area)
    elif job in STOVETOP:
        from .range_service import cook_service

        cook_service(area)
    elif job in WASH_SERVICE:
        from .sink_service import wash_service

        wash_service(area)
    elif job.site == "baking":
        from .bakery import bake

        bake(area)
    elif job in CLEANING:
        from .surfaces import surface

        surface(area)
    elif job.site == "meal":
        from .assembly import assemble

        assemble(area)
    elif job.site == "range":
        from .cookware import cook

        cook(area)
    elif job.site == "sink":
        from .washing import wash

        wash(area)
    else:
        dining(area)
    if area.loaded != len(job.moves):
        raise ValueError(f"Incomplete physical plan for {job.name}")


def dining(area):
    job = area.job.name
    x, y, d, v, s = area.x, area.y, area.dest, area.v, area.sign
    go = area.serve
    if job in {"set_cutlery", "set_lunch_place", "lay_soup_place"}:
        bowl = job == "lay_soup_place"
        area.dish("place_dish", 0, 0, 0.85 if bowl else 1.4, bowl=bowl, color=COLORS[v])
        a = s * (0.276, 0.265, 0.296)[v]
        go((a, y), (0.155, 0))
        go((-a, -y), (-0.155, 0))
    elif job in {"pouring_set", "set_salt_pepper"}:
        h = area.tray(area.job.goal, d, 0, 0.15, 0.26, COLORS[v])
        k = -1 if v == 1 else 1
        go((x, k * 0.065), (d, -0.068, h))
        go((x, -k * 0.065), (d, 0.066, h))
    elif job in {"clear_flatware", "clear_coffee"}:
        # Return tray split across two lanes to leave room for the gripper jaws.
        d = -s * 0.137
        h = area.tray(area.job.goal, d, 0, 0.277, 0.206, COLORS[v])
        if job == "clear_flatware":
            area.rest(
                "separator",
                ra.Asset("divider", (ra.Part("rail", (0, 0, 0.01), (0.006, 0.182, 0.014), STEEL),)),
                (d, 0),
            )
            z = 0
        else:
            x = s * (0.106, 0.147, 0.166)[v]
            z = area.dish("used_saucer", x, y, 1.0)
        go((x, y, z), (d + 0.067, 0, h))
        go((x + s * (0.144 if job == "clear_coffee" else 0.119), -y), (d - 0.067, 0, h))
    elif len(area.job.moves) == 2:
        d = -s * 0.116
        # A serving dish with its utensil to the diner's right.
        if job == "set_breakfast":
            h = area.fixture("egg_cup", d, 0)
        elif job == "share_preserves":
            h = area.tray("bread_board", d, 0, 0.17, 0.19, WOOD, 0.006)
        elif job == "serve_fruit_course":
            h = area.dish("compote_bowl", d, 0, 0.73, bowl=True)
        else:
            h = area.dish("bread_plate", d, 0, 1.16, color=COLORS[v])
        go((x, y), (d, 0, h))
        go((x + s * 0.116, -y), (d - 0.164, 0))
    else:
        # Keep a free approach lane to each of the three placements. Transfer
        # from the supply side to the diner's side or in the opposite direction.
        dx = (0.177, 0.17, 0.186)[v]
        origins = [(x, -0.083 * s), (0, -0.108 * s), (-x, -0.09 * s)]
        row = s * 0.082
        if job == "assemble_condiments":
            h = area.tray("condiment_tray", 0, row, 0.47, 0.138, WOOD)
            levels = h, h, h
        else:
            h = area.dish("service_plate", 0, row, 1.03, color=COLORS[v])
            levels = (
                h,
                area.dish("side_plate", -dx, row, 1.04) if job == "serve_pastry_selection" else 0,
                0,
            )
        go(origins[0], (0, row, levels[0]))
        go(origins[1], (-dx, row, levels[1]))
        go(origins[2], (dx, row, levels[2]))
