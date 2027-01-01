"""Crockery and pantry stations with local clearances for a parallel gripper."""

from dataclasses import replace
from functools import partial
from math import cos, sin, tau

import roboassets as ra

from .counter_service import _coaster, _fixed, _saucer, _tableware, _well
from .finishes import BLUE, DARK, STEEL, WHITE
from .jobs import BOTTLES, CANS, CUPS, SAUCES, SPICES, SWEET, TINS
from .loading import scaled
from .prep import AMBER, BERRY, COLORS, CORK, SAGE, WOOD, _fixture, _tray
from .tabletop import prop

# The first pantry release used full tins and jugs and a narrower tea chest.
_FIRST_PANTRY = "5b47f44177b6616a70fc983625c044fd203dd685"


def _package(key, v, *, original=False):
    """Return the body and height of the widest opposed grasp surfaces."""
    tint = COLORS[v]
    if key in CUPS:
        if v == 1:
            return _tableware(ra.load("tea_cup", fidelity="L1"), v, 0.70), 0.025
        size = (0.91, 1, 1.04 if original else 0.97)[v]
        return _tableware(ra.load("espresso_cup", fidelity="L1"), v, size), 0.030 * size
    parts = []

    def disk(name, r, z, h, color):
        parts.append(ra.Part(name, (0, 0, z), (r, h), color))

    def body(radius, height, profile, color):
        parts.append(
            ra.Part(
                "body_wall",
                (0, 0, height / 2),
                (radius, height),
                color,
                collision=False,
                profile=tuple((r, z - height / 2) for r, z in profile),
            )
        )

    if key in CANS:
        r, h = (0.029, 0.031, 0.028)[v], (0.096, 0.079, 0.087)[v]
        body(
            r,
            h,
            (
                (0, 0),
                (r - 0.005, 0),
                (r, 0.009),
                (r, h - 0.012),
                (r - 0.004, h - 0.004),
                (r - 0.004, h),
                (0, h),
            ),
            tint,
        )
        disk("base", r - 0.003, 0.002, 0.004, STEEL)
        disk("lip", r - 0.002, h - 0.002, 0.004, STEEL)
        disk("seal", r - 0.005, h, 0.001, DARK)
        disk("lid", r - 0.006, h + 0.0005, 0.001, STEEL)
        parts.append(
            ra.Part("tab", (0, 0.004, h + 0.0015), (0.012, 0.022, 0.0016), DARK, bevel=0.0007)
        )
        for i in range(3):
            disk(f"stripe_{i}", r + 0.0003, 0.017 + i * 0.005, 0.002, WHITE)
        disk("band", r + 0.0003, h * 0.65, h * 0.14, (AMBER, WHITE, CORK)[v])
    elif key in TINS:
        r = (0.029, 0.032 if original else 0.030, 0.027)[v]
        h = (0.072, 0.077, 0.084)[v]
        disk("tin", r, h / 2, h, tint)
        disk("lid", r + 0.001, h - 0.006, 0.012, CORK)
        disk("seam", r + 0.0004, 0.002, 0.004, STEEL)
        disk("label", r + 0.0002, h * 0.46, 0.029, WHITE)
        for i in range(5):
            parts.append(
                ra.Part(
                    f"leaf_{i}",
                    ((i - 2) * 0.005, -r, 0.46 * h),
                    (0.003, 0.002, 0.012 - 0.002 * abs(i - 2)),
                    SAGE,
                    bevel=0.0009,
                )
            )
    elif key in BOTTLES + SAUCES:
        r, h = (0.024, 0.027, 0.025)[v], (0.123, 0.089, 0.103)[v]
        fill = (SAGE, WOOD, AMBER)[v] if key in BOTTLES else (BERRY, DARK, AMBER)[v]
        body(
            r,
            h,
            (
                (0, 0),
                (r - 0.003, 0),
                (r, 0.005),
                (r, h * 0.66),
                (r - 0.003, h * 0.72),
                (0.012, h * 0.78),
                (0.011, h),
                (0, h),
            ),
            fill,
        )
        disk("cap", 0.014, h - 0.009, 0.018, DARK)
        disk("tamper_ring", 0.014, h - 0.021, 0.003, STEEL)
        disk("paper", r + 0.0002, h * 0.34, h * 0.35, WHITE)
        disk("band", r + 0.0004, h * 0.25, 0.006, fill)
    elif key in SWEET + SPICES:
        r, h = (0.026, 0.029, 0.030)[v], (0.087, 0.077, 0.071)[v]
        fill = (CORK, AMBER, BERRY)[v] if key in SWEET else (WOOD, BERRY, AMBER)[v]
        body(
            r,
            h,
            (
                (0, 0),
                (r - 0.003, 0),
                (r, 0.006),
                (r, h - 0.018),
                (r - 0.004, h - 0.012),
                (r - 0.004, h),
                (0, h),
            ),
            fill,
        )
        disk("lid", r, h - 0.006, 0.012, STEEL if key in SPICES else DARK)
        disk("paper", r + 0.0003, h * 0.40, 0.023, WHITE)
        disk("stripe", r + 0.0005, h * 0.50, 0.003, tint)
        disk("foot", r - 0.001, 0.003, 0.004, STEEL)
    elif key.startswith("pepper") or key == "salt":
        r, h = (0.021, 0.024, 0.023)[v], (0.104, 0.08, 0.075)[v]
        body(
            r,
            h,
            ((0, 0), (r, 0), (r, h * 0.55), (r - 0.005, h * 0.74), (r - 0.003, h), (0, h)),
            WHITE if key == "salt" else DARK,
        )
        disk("cap", r - 0.001, h - 0.008, 0.016, STEEL)
        for i in range(7):
            parts.append(
                ra.Part(
                    f"hole_{i}",
                    (0.01 * cos(i * tau / 7), 0.01 * sin(i * tau / 7), h),
                    (0.0016, 0.001),
                    DARK,
                )
            )
    elif key.startswith("sugar"):
        r, h = (0.029, 0.031, 0.032)[v], (0.069, 0.058, 0.065)[v]
        body(
            r,
            h,
            (
                (0, 0),
                (0.024, 0),
                (r, 0.008),
                (r, h - 0.014),
                (r - 0.005, h - 0.008),
                (0, h - 0.008),
            ),
            WHITE,
        )
        disk("lid", r, h - 0.009, 0.006, tint)
        disk("knob", 0.008, h - 0.003, 0.006, WOOD)
    elif key.endswith("_jug"):
        r, h = (0.027, 0.030, 0.029)[v], (0.077, 0.068, 0.083)[v]
        body(
            r,
            h,
            (
                (0, 0),
                (r - 0.004, 0),
                (r, 0.008),
                (r, h * 0.55),
                (r - 0.004, h * 0.85),
                (r, h),
                (r - 0.003, h),
                (r - 0.006, h * 0.85),
                (r - 0.003, h * 0.55),
                (r - 0.003, 0.008),
                (0, 0.008),
            ),
            tint,
        )
        for i in (0, 1):
            parts.append(
                ra.Part(
                    f"bridge_{i}",
                    (0, -r - 0.009, h * (0.32 + i * 0.42)),
                    (0.009, 0.022, 0.008),
                    tint,
                    bevel=0.003,
                )
            )
        parts.append(
            ra.Part(
                "handle", (0, -r - 0.018, 0.53 * h), (0.009, 0.008, h * 0.42), tint, bevel=0.003
            )
        )
        parts.append(ra.Part("spout", (0, r, 0.94 * h), (0.014, 0.014, 0.009), tint, bevel=0.004))
    else:
        raise ValueError(key)
    if key in BOTTLES + SAUCES + CANS or (not original and (key in TINS or key.endswith("_jug"))):
        # Model a light, partly filled package. Pinch below the shoulder.
        mass, grip = 0.085, h * 0.46
    else:
        mass, grip = 0.12 * (r / 0.03) ** 2 * (h / 0.08), h * 0.45
    return prop(key, (r, h), mass, parts), grip


def arrange_pantry(st, job, places, base, point, rest, carry, fixed, v, sign):
    original = st.recorded_revision == _FIRST_PANTRY
    package = partial(_package, original=original)
    x = sign * (0.118, 0.152, 0.186)[v]
    dest = -sign * (0.13, 0.167, 0.123)[v]
    y = (0.032, -0.030, 0.0)[v]
    dy = (-0.029, 0.026, -0.002)[v]
    st.contact_wells = {}

    def support(name, cx, cy):
        if name in {"counter", "hold"}:
            return cy, 0
        if name == "saucer":
            dish = ra.Place(name, scaled(_saucer(WHITE), 1.33), tuple(point(cx, cy)), base.yaw)
            places[name] = dish
            pad = _well(dish)
            st.contact_wells[name] = pad
            fixed.append(pad)
            return cy, pad.asset.parts[0].size[-1]
        if name == "coaster":
            rest(name, _coaster(), (cx, cy))
            return cy, 0.006
        if name in {"trivet", "cutting_board"}:
            obj, h = _fixture(name, v)
            rest(name, obj, (cx, cy))
            return cy, h
        tint = {
            "cooler": BLUE,
            "wash_tray": SAGE,
            "spice_rack": WOOD,
            "coffee_tray": DARK,
            "breakfast_tray": WHITE,
            "tea_chest": WOOD,
        }.get(name, CORK)
        lip = {
            "cooler": 0.045,
            "wash_tray": 0.026,
            "cruet_caddy": 0.035,
            "sauce_caddy": 0.033,
            "tea_chest": 0.035,
            "spice_rack": 0.021,
        }.get(name, 0.013)
        # Reserve insertion clearance around each jar for the settling motion.
        wide = not original and (name == "tea_chest" or job.cue == "to_row")
        bay = 0.046 if wide else 0.04
        tray = _tray(name, 0.164, max(0.25, 6 * bay), tint, lip)
        if name in {"spice_rack", "tea_chest"}:
            dividers = tuple(
                ra.Part(f"divider_{i + 1}", (0, i * bay, 0.009), (0.152, 0.004, 0.012), WOOD)
                for i in (-1, 1)
            )
            tray = replace(tray, parts=(*tray.parts, *dividers))
        if name == "cooler":
            ice = tuple(
                ra.Part(
                    f"ice_{i + 1}_{j}",
                    (i * 0.047, (j - 1) * 0.024 + i * 0.083, 0.017),
                    (0.029, 0.021, 0.022),
                    ra.Finish((177, 216, 238)),
                    bevel=0.004,
                )
                for i in (-1, 1)
                for j in range(3)
            )
            tray = replace(tray, parts=(*tray.parts, *ice))
        rest(name, tray, (cx, 0))
        return 0, 0.006

    y, z = support(job.source, x, y)
    dy, h = support(job.goal, dest, dy)
    cue = job.cue
    if cue in {"from_row", "to_row", "row"}:
        keys = CANS if cue == "row" else SPICES
        for i in (-1, 1):
            j = (v + i) % 3
            # The wrist lens sits 84 mm behind the pinch point. Stagger
            # the two smaller containers along a diagonal through the slot
            # so neither lid is directly below the lens during insertion.
            obj = scaled(package(keys[j], j)[0], 0.70)
            center = x if cue == "from_row" else dest
            rest(
                "neighbor_" + str(i + 1),
                _fixed(obj),
                (
                    center + i * 0.047,
                    i * {"row": 0.086, "to_row": 0.092, "from_row": 0.08}[cue],
                    0.006,
                ),
            )
    partners = {
        "sugar": "sugar_bowl",
        "coffee": "espresso_cup",
        "pair_cruets": BOTTLES[(v + 1) % 3],
        "salt": "salt",
        "sauce": SAUCES[(v + 1) % 3],
        "breakfast": "tea_cup",
    }
    if cue in partners:
        source = cue in {"sauce", "breakfast"}
        # Keep the furthest lateral bottle on the near side of the caddy
        # so the raised elbow clears the upper cabinets.
        side = -1 if v == 1 or (cue == "sauce" and v == 2) else 1
        partner = partners[cue]
        other = package(partner, 1 if partner == "tea_cup" else v)[0]
        rest("companion", _fixed(other), (x if source else dest, side * 0.056, 0.006))
        if source:
            y = -side * 0.052
        else:
            dy = -side * 0.052
    if cue == "height":
        for i, xx in enumerate((-sign * 0.159, 0)):
            obj = scaled(package(TINS[i], i)[0], 1.32)
            st.distractors.append(
                ra.Place(
                    f"tall_tin_{i}", obj, tuple(point(xx, 0.045 if i == 0 else -0.066)), base.yaw
                )
            )
    item, grip = package(st.item, v)
    carry(st.item, item, (x, y, z), (dest, dy, h), grip)
