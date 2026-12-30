"""Furnished worktop layouts for selection, preparation and service."""

from dataclasses import replace
from math import cos, sin, tau

import roboassets as ra

from .counter_service import _basket, _fixed, _saucer, _tableware, _well
from .finishes import BLUE, DARK, STEEL, WHITE
from .jobs import BAKES, DESSERT, EGGS, HOME, PANTRY
from .loading import scaled
from .tabletop import prop

WOOD = ra.Finish((170, 112, 65))
CORK = ra.Finish((203, 153, 93))
SAGE = ra.Finish((71, 119, 98))
BERRY = ra.Finish((148, 55, 88))
AMBER = ra.Finish((205, 125, 44))
COLORS = (BLUE, SAGE, BERRY)
FOOD = {
    "apple": (0.78, 0.031),
    "pear": (0.74, 0.030),
    "lemon": (0.91, 0.037),
    "kiwi": (0.94, 0.030),
    "lime": (0.91, 0.028),
    "plum": (0.94, 0.030),
    "apricot": (1.04, 0.021),
    "salad_tomato": (0.86, 0.023),
    "garlic": (0.88, 0.021),
}


def _food(key, v, cue=""):
    if key == "key_lime":
        return scaled(ra.load("lime", fidelity="L1"), 0.74), 0.022
    if key in FOOD:
        scale, grip = FOOD[key]
        size = (0.94, 1.0, 1.04)[v] if cue != "smallest" else 0.87
        a = scaled(ra.load(key, fidelity="L1"), scale * size)
        if cue == "bruise":
            # A dark patch high on one shoulder, visible from the wrist.
            skin = next(p for p in a.parts if p.profile)
            z = skin.center[2] + skin.size[1] * 0.18
            spot = ra.Part(
                "bruise",
                (0, -skin.size[0] * 0.85, z),
                (0.011, 0.011, 0.011),
                ra.Finish((83, 47, 24)),
                "body",
                collision=False,
                bevel=0.005,
            )
            a = replace(a, parts=(*a.parts, spot))
        return a, grip * size
    if key in EGGS:
        a = scaled(ra.load("egg", fidelity="L1"), (0.92, 1.00, 1.06)[v])
        hue = (WHITE, ra.Finish((177, 113, 66)), ra.Finish((219, 183, 129)))[v]
        parts = [replace(p, finish=hue) if p.visible else p for p in a.parts]
        if key == "speckled_egg":
            for i in range(14):
                theta = i * 2.4
                parts.append(
                    ra.Part(
                        f"fleck_{i}",
                        (0.021 * cos(theta), 0.021 * sin(theta), 0.037 + i * 0.0006),
                        (0.001, 0.001, 0.002),
                        WOOD,
                        "body",
                        collision=False,
                    )
                )
        return replace(a, parts=tuple(parts)), 0.028
    if key in BAKES:
        tint = (AMBER, ra.Finish((102, 55, 32)), CORK)[v]
        parts = [
            ra.Part(
                "wrapper",
                (0, 0, 0.018),
                (0.027, 0.036),
                CORK,
                collision=False,
                profile=((0, -0.018), (0.022, -0.018), (0.027, 0.018), (0, 0.018)),
            ),
            ra.Part(
                "crown",
                (0, 0, 0.041),
                (0.031, 0.026),
                tint,
                collision=False,
                profile=(
                    (0, -0.013),
                    (0.026, -0.013),
                    (0.031, -0.005),
                    (0.029, 0.004),
                    (0.022, 0.01),
                    (0.011, 0.013),
                    (0, 0.013),
                ),
            ),
        ]
        for i in range(8):
            theta = tau * i / 8
            parts.append(
                ra.Part(
                    f"topping_{i}",
                    (0.016 * cos(theta), 0.016 * sin(theta), 0.052),
                    (0.003, 0.004),
                    (BERRY, DARK, WHITE)[v],
                )
            )
        size = (0.88, 0.94, 1.0)[v]
        return scaled(prop(key, (0.029, 0.055), 0.076, parts), size), 0.030 * size
    scale = (0.64, 0.67, 0.70)[v]
    dish = _tableware(ra.load("ramekin", fidelity="L1"), v, scale)
    if key in DESSERT:
        fill = ra.Part(
            "dessert",
            (0, 0, 0.033 * scale),
            (0.040 * scale, 0.018 * scale),
            (CORK, ra.Finish((89, 48, 33)), AMBER)[v],
            "body",
            collision=False,
        )
        dish = replace(dish, parts=(*dish.parts, fill))
    return dish, 0.034 * scale


def _tray(name, width, depth, tint, lip=0.016):
    parts = [ra.Part("bed", (0, 0, 0.003), (width, depth, 0.006), tint, bevel=0.002)]
    for i in (-1, 1):
        parts.extend(
            (
                ra.Part(
                    f"side_{i + 1}",
                    (i * (width / 2 - 0.003), 0, lip / 2),
                    (0.006, depth, lip),
                    tint,
                    bevel=0.002,
                ),
                ra.Part(
                    f"end_{i + 1}",
                    (0, i * (depth / 2 - 0.003), lip / 2),
                    (width - 0.012, 0.006, lip),
                    tint,
                    bevel=0.002,
                ),
            )
        )
    return ra.Asset(name, parts)


def _fixture(name, v):
    if name == "cutting_board":
        return ra.Asset(
            name,
            (
                ra.Part("wood", (0, 0, 0.009), (0.202, 0.19, 0.018), WOOD, bevel=0.007),
                *(
                    ra.Part(
                        f"inlay_{i + 1}",
                        (i * 0.078, 0, 0.018),
                        (0.005, 0.181, 0.0005),
                        CORK,
                        collision=False,
                    )
                    for i in (-1, 1)
                ),
            ),
        ), 0.018
    if name == "scale":
        parts = [
            ra.Part("scale_body", (0, 0, 0.014), (0.16, 0.196, 0.028), WHITE, bevel=0.009),
            ra.Part("platform", (0, 0, 0.035), (0.074, 0.014), STEEL),
            ra.Part("display", (0, -0.086, 0.029), (0.052, 0.017, 0.002), DARK, bevel=0.0009),
        ]
        for i in (-1, 1):
            parts.append(ra.Part(f"key_{i + 1}", (i * 0.05, -0.084, 0.029), (0.008, 0.002), BLUE))
        return ra.Asset(name, parts), 0.042
    if name == "produce_basket":
        return _basket(), 0.004
    if name == "trivet":
        return ra.Asset(
            name,
            (
                ra.Part("cork", (0, 0, 0.007), (0.076, 0.014), CORK),
                ra.Part("stripe", (0, 0, 0.006), (0.0761, 0.002), WOOD, collision=False),
            ),
        ), 0.014
    if name == "cooling_rack":
        parts = [ra.Part("surface", (0, 0, 0.009), (0.19, 0.184, 0.018), STEEL, visible=False)]
        for i in range(15):
            parts.append(
                ra.Part(
                    f"wire_{i}",
                    (0, 0.013 * (i - 7), 0.016),
                    (0.19, 0.004, 0.004),
                    STEEL,
                    collision=False,
                    round_axis="x",
                )
            )
        for i in (-1, 1):
            parts.append(
                ra.Part(
                    f"rail_{i + 1}",
                    (i * 0.085, 0, 0.007),
                    (0.006, 0.184, 0.014),
                    STEEL,
                    collision=False,
                )
            )
        return ra.Asset(name, parts), 0.018
    if name == "egg_cup":
        return ra.Asset(
            name,
            (
                ra.Part("foot", (0, 0, 0.004), (0.033, 0.008), WHITE),
                ra.Part("stem", (0, 0, 0.013), (0.015, 0.012), COLORS[v]),
                ra.Part("bed", (0, 0, 0.021), (0.038, 0.005), WHITE),
                *(
                    ra.Part(
                        f"cradle_{i + 1}",
                        (0, i * 0.034, 0.024),
                        (0.048, 0.006, 0.011),
                        WHITE,
                        bevel=0.002,
                    )
                    for i in (-1, 1)
                ),
            ),
        ), 0.0235
    if name in {"baking_sheet", "compost_tray"}:
        return _tray(name, 0.174, 0.24, STEEL if name == "baking_sheet" else SAGE), 0.006
    raise ValueError(name)


def arrange(st, job, places, base, point, rest, carry, fixed, v, sign):
    if job in HOME:
        from .home import arrange_home

        arrange_home(st, job, places, base, point, rest, carry, fixed, v, sign)
        return
    if job in PANTRY:
        from .pantry import arrange_pantry

        arrange_pantry(st, job, places, base, point, rest, carry, fixed, v, sign)
        return

    def fixture(name, x, y):
        if name in {"counter", "hold"}:
            return 0
        if name in {"fruit_bowl", "prep_bowl", "mixing_bowl", "serving_plate"}:
            obj = (
                scaled(_saucer(WHITE), 1.4)
                if name == "serving_plate"
                else scaled(ra.load("bowl", fidelity="L1"), (0.92, 1.00, 1.06)[v])
            )
            place = ra.Place(name, obj, tuple(point(x, y)), base.yaw)
            places[name] = place
            pad = _well(place)
            st.contact_wells[name] = pad
            fixed.append(pad)
            return pad.asset.parts[0].size[-1]
        obj, h = _fixture(name, v)
        rest(name, obj, (x, y))
        return h

    def other(name, obj, x, y, z=0):
        st.distractors.append(ra.Place(name, obj, tuple(point(x, y, z)), base.yaw))

    st.contact_wells = {}
    x = sign * (0.119, 0.163, 0.187)[v]
    y = (0.031, -0.029, 0.007)[v]
    dest = -sign * (0.135, 0.178, 0.127)[v]
    dy = (-0.026, 0.016, 0.037)[v]
    if job.cue == "between":
        y = 0
    if job.source == "baking_sheet":
        y = 0
    if job.goal in {"produce_basket", "baking_sheet", "compost_tray"}:
        dy = 0
    start = fixture(job.source, x, y)
    end = fixture(job.goal, dest, dy)
    item, grip = _food(st.item, v, job.cue)
    if job.cue == "pair":
        rest("other_ramekin", _fixed(_food("flan_dish", (v + 1) % 3)[0]), (dest, 0.055, end))
        dy = -0.052
    if job.cue == "gap":
        for i in (-1, 1):
            other(f"neighbor_{i + 1}", _food("apricot", i + 1)[0], dest, i * 0.076, end)
    if job.cue in {"citrus", "smallest", "between", "odd", "bruise"}:
        partners = {
            "citrus": ("plum", "apple"),
            "smallest": ("apple", "pear"),
            "between": ("apple", "apple"),
            "odd": ("lime", "lime"),
            "bruise": (st.item, st.item),
        }[job.cue]
        for i, key in enumerate(partners):
            if job.cue == "bruise":
                xx, yy = 0, (-0.080, 0.081)[i]
            elif job.cue == "between":
                xx, yy = x, (-0.095, 0.095)[i]
            else:
                xx, yy = (-sign * 0.175, 0.042) if i == 0 else (0, -0.068)
            other(f"alternative_{i}", _food(key, 2)[0], xx, yy)
    carry(st.item, item, (x, y, start), (dest, dy, end), grip)
