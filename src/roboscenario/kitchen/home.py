"""Setting, cleanup, hand tools and paired portions at the kitchen counter."""

from dataclasses import replace

import roboassets as ra

from .counter_service import _fixed, _plate, _saucer, _spoon, _tableware, _well
from .finishes import DARK, STEEL, WHITE
from .jobs import BAKES, BRUSHES, SPICES, SPONGES, SPOONS, TINS, TONGS
from .loading import scaled
from .pantry import _package
from .prep import COLORS, CORK, SAGE, WOOD, _fixture, _food, _tray
from .tabletop import prop

# The first counter release used a shallower caddy. The following release
# widened it before the spoon pickup changed sides in the next commit.
_FIRST_COUNTER = "646b1cd9e8d26e6aae676464500397952f16aa88"
_WIDE_CADDY = "6d244a8dbe071187fd5b16224e9ed2070ba7e555"


def _tool(key, v):
    """Pinch a broad handle or a compact object across its narrow axis."""
    color = COLORS[v]
    size = (0.88, 0.95, 1.0)[v]
    if key in SPOONS:
        return _tableware(_spoon(), v, size), 0.016 * size
    parts = []

    def block(name, x, y, z, w, d, h, c, bevel=0.002):
        parts.append(ra.Part(name, (x, y, z), (w, d, h), c, bevel=bevel))

    if key in SPONGES:
        dims = (0.059, 0.106, 0.034)
        block("foam", 0, 0, 0.014, 0.059, 0.106, 0.028, (CORK, WHITE, SAGE)[v], 0.009)
        block("abrasive", 0, 0, 0.031, 0.058, 0.105, 0.006, color)
        for i in range(6):
            block(f"rib_{i}", 0, (i - 2.5) * 0.015, 0.034, 0.050, 0.004, 0.001, DARK, 0.0004)
    elif key.endswith("_napkin"):
        dims = (0.066, 0.119, 0.032)
        for i in range(4):
            block(f"fold_{i}", 0, 0, 0.004 + 0.008 * i, 0.066, 0.119, 0.008, color, 0.0039)
        for i in range(v + 1):
            block(f"stripe_{i}", 0, -0.05 + i * 0.007, 0.032, 0.059, 0.003, 0.0006, WHITE, 0.0002)
    elif key.endswith("_soap"):
        dims = (0.058, 0.094, 0.036)
        block(
            "bar",
            0,
            0,
            0.018,
            *dims,
            (ra.Finish((187, 149, 207)), CORK, ra.Finish((114, 194, 144)))[v],
            0.015,
        )
        for i in (-1, 1):
            block(f"leaf_{i + 1}", 0.007 * i, 0.004 * i, 0.036, 0.01, 0.021, 0.002, WHITE, 0.0009)
    else:
        dims = (0.028, 0.17, 0.032)
        if key in TONGS:
            for i in (-1, 1):
                block(f"arm_{i + 1}", i * 0.011, 0, 0.016, 0.006, 0.153, 0.029, STEEL)
                block(f"pad_{i + 1}", i * 0.011, -0.062, 0.016, 0.009, 0.046, 0.032, color, 0.004)
            block("hinge", 0, 0.076, 0.016, 0.028, 0.018, 0.032, DARK, 0.008)
            parts.append(ra.Part("pin", (0, 0.076, 0.032), (0.005, 0.002), STEEL))
        else:
            block("grip", 0, 0.023, 0.016, 0.028, 0.124, 0.032, color, 0.011)
            block("neck", 0, -0.044, 0.016, 0.016, 0.042, 0.014, STEEL)
            if key.endswith("_peeler"):
                for i in (-1, 1):
                    block(f"fork_{i + 1}", i * 0.023, -0.067, 0.011, 0.006, 0.036, 0.022, STEEL)
                block("yoke", 0, -0.053, 0.012, 0.05, 0.008, 0.016, STEEL)
                for i in (-1, 1):
                    block(
                        f"blade_{i + 1}",
                        0,
                        -0.073 + i * 0.004,
                        0.012,
                        0.043,
                        0.005,
                        0.002,
                        STEEL,
                        0.0008,
                    )
            elif key in BRUSHES:
                block("head", 0, -0.065, 0.024, 0.051, 0.04, 0.016, WOOD, 0.007)
                for i in range(6):
                    block(
                        f"bristles_{i}",
                        (i - 2.5) * 0.008,
                        -0.065,
                        0.009,
                        0.006,
                        0.033,
                        0.018,
                        WHITE,
                    )
            else:
                block("ferrule", 0, -0.052, 0.015, 0.048, 0.018, 0.016, STEEL)
                for i in range(8):
                    block(
                        f"bristles_{i}",
                        (i - 3.5) * 0.0055,
                        -0.071,
                        0.008,
                        0.005,
                        0.028,
                        0.016,
                        CORK,
                    )
    return scaled(prop(key, dims, 0.072, parts), size), size * dims[-1] / 2


def _drainer(name, v):
    tint = COLORS[v]
    parts = [ra.Part("pan", (0, 0, 0.003), (0.135, 0.218, 0.006), tint, bevel=0.002)]
    for i in range(13):
        parts.append(
            ra.Part(
                f"rib_{i}",
                (0, (i - 6) * 0.016, 0.008),
                (0.123, 0.006, 0.006),
                WHITE,
                bevel=0.002,
                collision=False,
            )
        )
    parts.append(ra.Part("surface", (0, 0, 0.008), (0.123, 0.20, 0.006), WHITE, visible=False))
    return ra.Asset(name, parts)


def arrange_home(st, job, places, base, point, rest, carry, fixed, v, sign):
    st.contact_wells = {}
    narrow = st.recorded_revision == _FIRST_COUNTER
    slot = 0.055 if narrow else 0.061
    x = sign * (0.127, 0.166, 0.18)[v]
    dest = -sign * (0.134, 0.157, 0.15)[v]
    y = (0.034, -0.034, 0.005)[v]

    def well(name, obj, ax, ay):
        dish = ra.Place(name, obj, tuple(point(ax, ay)), base.yaw)
        places[name] = dish
        pad = _well(dish)
        st.contact_wells[name] = pad
        fixed.append(pad)
        return pad.asset.parts[0].size[-1]

    def surface(name, ax, ay):
        if name == "counter":
            return 0
        if name in {"drying_rack", "drain_board", "soap_dish"}:
            rest(name, _drainer(name, v), (ax, ay))
            return 0.011
        if name in {"serving_board", "prep_board", "cutting_board"}:
            obj, h = _fixture("cutting_board", v)
            rest(name, obj, (ax, ay))
            return h
        if name in {"cutlery_tray", "utensil_bin"}:
            tray = _tray(name, 0.158, 0.222, STEEL if name == "cutlery_tray" else WOOD, 0.021)
        elif name == "sink_caddy":
            tray = _tray(name, 0.168, 0.230 if narrow else 0.264, COLORS[v], 0.026)
            pad = 0.055 if narrow else 0.065
            rest("scrub_pad", _fixed(_tool("foam_sponge", 1)[0]), (ax, ay + pad, 0.006))
        elif name == "napkin_holder":
            tray = _tray(name, 0.14, 0.163, WOOD, 0.018)
        else:
            tray = _tray(name, 0.16, 0.222, STEEL if name == "baking_sheet" else SAGE)
        rest(name, tray, (ax, ay))
        return 0.006

    if job.cue in {"tea", "lunch", "order", "clear", "dip"}:
        _pair(st, job, rest, carry, well, surface, x, dest, v)
        return
    dy = -y
    if job.cue in {"setting", "bowl"}:
        # The robot faces local -Y. Its right is -X.
        hand = -1 if job.cue == "bowl" else 1
        dest = -sign * (0.079 if sign == hand else abs(dest) + 0.052)
        x = sign * (0.165, 0.19, 0.224)[v]
        obj = (
            scaled(ra.load("bowl", fidelity="L1"), 0.82)
            if job.cue == "bowl"
            else scaled(_saucer(WHITE), 1.34)
        )
        well("place_dish", obj, dest - hand * 0.164, dy)
    if job.cue == "plate":
        rest("used_plate", _fixed(_plate(WHITE)), (x - sign * 0.11, y))
    if job.source == "sink_caddy":
        y = 0
    if job.goal in {"sink_caddy", "prep_board"}:
        dy = 0
    z = surface(job.source, x, y)
    h = surface(job.goal, dest, dy)
    if job.source == "sink_caddy":
        y = -slot
    if job.goal == "sink_caddy":
        dy = -slot
    if job.goal == "prep_board":
        rest(
            "ingredient",
            _fixed(_food(("apple", "pear", "kiwi")[v], v)[0]),
            (dest - 0.062, 0.052, h),
        )
        dest += 0.065
    obj, grip = _tool(st.item, v)
    carry(st.item, obj, (x, y, z), (dest, dy, h), grip)


def _pair(st, job, rest, carry, well, surface, x, dest, v):
    cue = job.cue
    first = st.item
    if cue == "tea":
        h = well("saucer", scaled(_saucer(WHITE), 1.23), dest + 0.033, 0)
        one, g1 = _package(first, v)
        two, g2 = _tool(SPOONS[v], v)
        carry(first, one, (x, 0.055), (dest + 0.033, 0, h), g1)
        # Leave clearance between the open jaw and the edge of the saucer.
        early = st.recorded_revision in (_FIRST_COUNTER, _WIDE_CADDY)
        spoon_x = x + 0.111 if v == 0 and not early else x - 0.111
        carry("spoon", two, (spoon_x, -0.021), (dest - 0.122, 0), g2)
    elif cue == "clear":
        z = surface("cutting_board", x, 0)
        h1 = well("fruit_bowl", scaled(ra.load("bowl", fidelity="L1"), 0.73), dest, -0.067)
        h2 = well("garlic_dish", _saucer(SAGE), dest, 0.08)
        one, g1 = _food(first, v)
        two, g2 = _food("garlic", v)
        carry(first, one, (x, 0.047, z), (dest, -0.067, h1), g1)
        carry("garlic", two, (x, -0.047, z), (dest, 0.08, h2), g2)
    elif cue == "order":
        rest(
            "counter_shelf",
            ra.Asset(
                "shelf",
                (
                    ra.Part("plank", (0, 0, 0.022), (0.214, 0.13, 0.014), WOOD, bevel=0.004),
                    *(
                        ra.Part(
                            f"foot_{i + 1}", (i * 0.086, 0, 0.0075), (0.014, 0.118, 0.015), STEEL
                        )
                        for i in (-1, 1)
                    ),
                ),
            ),
            (dest, 0),
        )
        one, g1 = _package(first, v)
        two, g2 = _package(TINS[(v + 1) % 3], (v + 1) % 3)
        carry(first, scaled(one, 0.76), (x, 0.065), (dest + 0.054, 0, 0.029), g1 * 0.76)
        carry("tall_tin", two, (x, -0.055), (dest - 0.054, 0, 0.029), g2)
    else:
        lunch = cue == "lunch"
        tray = _tray(job.goal, 0.172, 0.24, COLORS[v], 0.025 if lunch else 0.015)
        if lunch:
            tray = replace(
                tray,
                parts=(*tray.parts, ra.Part("divider", (0, 0, 0.015), (0.16, 0.005, 0.024), WHITE)),
            )
        rest(job.goal, tray, (dest, 0))
        if lunch:
            one, g1 = _food(first, v)
            two, g2 = _food(BAKES[v], v)
        else:
            one = _tableware(_plate(), v, (0.9, 0.95, 1)[v])
            g1 = 0.016
            two, g2 = _package(SPICES[v], v)
        swap = -1 if v == 1 or (not lunch and v == 0) else 1
        carry(first, one, (x, swap * 0.059), (dest, -0.056, 0.006), g1)
        carry("muffin" if lunch else "seasoning", two, (x, -swap * 0.059), (dest, 0.056, 0.006), g2)
