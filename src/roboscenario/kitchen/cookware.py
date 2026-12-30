"""Cooktop workstations with measured utensil motion and open cookware."""

from dataclasses import replace
from math import cos, sin, tau

import roboassets as ra

from . import service_jobs as a
from .finishes import DARK, STEEL, WHITE
from .loading import scaled
from .prep import AMBER, COLORS, CORK, SAGE, WOOD
from .tabletop import prop

TOOLS = a.SPOON_STICKS + a.WHISKS + a.MASHERS + a.BASTERS + a.SPATULAS + a.PADDLES
GUARD = 0.0004
IVORY = ra.Finish((245, 215, 171))
SEAR = ra.Finish((97, 45, 26))
GOLD = ra.Finish((216, 146, 62))


def utensil(key, v):
    # A broad stable head, a stainless shank and a non-slip barrel.
    color = COLORS[v]
    material = WOOD if key in a.PADDLES + a.SPOON_STICKS else STEEL
    r = (0.0205, 0.023, 0.0215)[v]
    parts = [
        ra.Part(
            "handle",
            (0, 0, 0.118),
            (r, 0.088),
            color,
            collision=False,
            profile=(
                (0, -0.044),
                (r - 0.003, -0.044),
                (r, -0.039),
                (r, 0.038),
                (r - 0.004, 0.044),
                (0, 0.044),
            ),
        ),
        ra.Part("end_cap", (0, 0, 0.164), (r - 0.003, 0.005), STEEL),
        ra.Part("shaft", (0, 0, 0.052), (0.008, 0.065), material),
        ra.Part("collar", (0, 0, 0.076), (r, 0.009), STEEL),
    ]
    if key in a.WHISKS:
        for i in range(10):
            t = tau * i / 10
            parts.append(
                ra.Part(f"wire_{i}", (0.019 * cos(t), 0.019 * sin(t), 0.029), (0.0014, 0.05), STEEL)
            )
        for z in (0.003, 0.054):
            parts.append(ra.Part(f"coil_{int(z * 1e3)}", (0, 0, z), (0.021, 0.005), STEEL))
    elif key in a.BASTERS:
        parts.append(ra.Part("ferrule", (0, 0, 0.027), (0.044, 0.024, 0.018), STEEL, bevel=0.004))
        for i in range(9):
            parts.append(
                ra.Part(
                    f"bristle_{i}",
                    ((i - 4) * 0.0046, 0, 0.010),
                    (0.004, 0.022, 0.020),
                    color,
                    bevel=0.001,
                )
            )
    elif key in a.MASHERS:
        parts.append(ra.Part("foot", (0, 0, 0.004), (0.026, 0.008), STEEL))
        for i in range(2):
            for j in (-1, 1):
                parts.append(
                    ra.Part(
                        f"arch_{i}_{j + 1}",
                        (j * 0.016 * i, j * 0.016 * (1 - i), 0.017),
                        (0.005, 0.005, 0.022),
                        STEEL,
                    )
                )
        parts.append(ra.Part("frame", (0, 0, 0.028), (0.02, 0.006), STEEL))
    else:
        wood = key in a.SPOON_STICKS + a.PADDLES
        if key in a.SPOON_STICKS:
            parts.append(
                ra.Part("head", (0, 0, 0.025), (0.041, 0.022, 0.050), material, bevel=0.010)
            )
            parts.append(
                ra.Part(
                    "bowl",
                    (0, 0.011, 0.024),
                    (0.026, 0.003, 0.034),
                    ra.Finish((126, 73, 42)),
                    bevel=0.001,
                )
            )
        else:
            parts.append(
                ra.Part(
                    "blade",
                    (0, 0, 0.025),
                    (0.044, 0.018, 0.050),
                    material if wood else color,
                    bevel=0.006,
                )
            )
            for i in range(3):
                parts.append(
                    ra.Part(
                        f"groove_{i}",
                        ((i - 1) * 0.01, 0.009, 0.022),
                        (0.003, 0.0008, 0.024),
                        CORK if wood else WHITE,
                    )
                )
    return prop(key, (r, 0.166), 0.065, parts, center=(0, 0, 0.083)), 0.094


def kitchen_piece(key, v):
    if key in TOOLS:
        return utensil(key, v)
    if key in a.MUSHROOMS:
        size = (0.94, 1, 1.08)[v]
        return scaled(ra.load("chestnut_mushroom", fidelity="L1"), size), 0.022 * size
    size = (0.91, 0.97, 1.02)[v]
    r = 0.031
    h = 0.036
    parts = []
    if key in a.DUMPLINGS + a.BUNS:
        h = 0.047 if key in a.DUMPLINGS else 0.054
        tint = IVORY if key in a.DUMPLINGS else WHITE
        parts.append(
            ra.Part(
                "wrapper",
                (0, 0, h / 2),
                (r, h),
                tint,
                collision=False,
                profile=(
                    (0, -h / 2),
                    (0.022, -h / 2),
                    (0.03, -h * 0.34),
                    (r, 0),
                    (0.028, h * 0.2),
                    (0.018, h * 0.38),
                    (0.008, h * 0.45),
                    (0, h * 0.46),
                ),
            )
        )
        for i in range(9):
            t = i * tau / 9
            parts.append(
                ra.Part(
                    f"pleat_{i}", (0.010 * cos(t), 0.010 * sin(t), 0.89 * h), (0.005, 0.008), tint
                )
            )
        parts.append(ra.Part("pinch", (0, 0, h - 0.004), (0.007, 0.008), tint))
    elif key in a.PEPPERS:
        tint = (AMBER, SAGE, ra.Finish((188, 43, 29)))[v]
        h = 0.042
        for i in range(4):
            t = i * tau / 4
            parts.append(
                ra.Part(
                    f"lobe_{i}",
                    (0.011 * cos(t), 0.011 * sin(t), h * 0.5),
                    (0.034, 0.034, h),
                    tint,
                    bevel=0.014,
                )
            )
        parts.append(ra.Part("core", (0, 0, h - 0.002), (0.010, 0.007), IVORY))
    elif key in a.HASH + a.MEDALLIONS + a.PANCAKES:
        pancake = key in a.PANCAKES
        tint = GOLD if key in a.HASH else CORK if pancake else ra.Finish((131, 70, 47))
        h = 0.032 if pancake else 0.038
        parts.append(
            ra.Part(
                "body",
                (0, 0, h / 2),
                (r, h),
                tint,
                collision=False,
                profile=(
                    (0, -h / 2),
                    (0.027, -h / 2),
                    (r, -h / 2 + 0.005),
                    (r, h / 2 - 0.006),
                    (0.027, h / 2),
                    (0, h / 2),
                ),
            )
        )
        parts.append(
            ra.Part("brown_top", (0, 0, h - 0.001), (0.027, 0.002), AMBER if pancake else tint)
        )
        for i in range(19):
            t = i * 2.4
            rho = 0.024 * ((i + 1) / 19) ** 0.5
            parts.append(
                ra.Part(
                    f"crumb_{i}",
                    (rho * cos(t), rho * sin(t), h),
                    (0.0015 + 0.0005 * (i % 3), 0.0005),
                    CORK if i % 2 else SEAR if not pancake else GOLD,
                )
            )
    else:
        raise ValueError(key)
    return scaled(prop(key, (r, h), 0.054, parts), size), max(0.017, 0.5 * h * size)


def vessel(area, x, kind, liquid):
    # The well is open to the robot. Four narrow contact bars back the rolled
    # rim and a flat circular base supports the food. The visual surface inside
    # the pan is permeable, as in the wash basin.
    griddle = kind in {
        "griddle",
        "breakfast_griddle",
        "breakfast_platter",
        "pancake_stack",
        "mushroom_hash",
    }
    steamer = kind in {"steam_basket", "dim_sum_plates"}
    pot = area.job.between and not griddle
    r = 0.125 if not pot else 0.11
    rim = 0.016 if griddle else 0.075 if pot else 0.041 if steamer else 0.032
    tint = WOOD if steamer else DARK if griddle else COLORS[area.v]
    floor = 0.011 if steamer else 0.008
    pan = [
        ra.Part("well", (0, 0, floor / 2), (r - 0.006, floor), CORK if steamer else DARK),
        ra.Part(
            "enamel",
            (0, 0, rim / 2),
            (r, rim),
            tint,
            collision=False,
            profile=(
                (0.002, -rim / 2),
                (r - 0.009, -rim / 2),
                (r, -rim / 2 + 0.006),
                (r, rim / 2 - 0.002),
                (r - 0.002, rim / 2),
                (r - 0.006, rim / 2),
                (r - 0.008, -rim / 2 + floor),
                (0.002, -rim / 2 + floor),
                (0.002, -rim / 2),
            ),
        ),
        ra.Part(
            "lip",
            (0, 0, rim - 0.002),
            (r, 0.004),
            CORK if steamer else STEEL,
            collision=False,
            profile=(
                (r - 0.004, -0.002),
                (r, -0.002),
                (r, 0.002),
                (r - 0.004, 0.002),
                (r - 0.004, -0.002),
            ),
        ),
    ]
    if steamer:
        for j in range(-5, 6):
            xx = 0.019 * j
            pan.append(
                ra.Part(
                    f"slat_{5 + j}",
                    (xx, 0, floor),
                    (0.006, 2 * ((r - 0.011) ** 2 - xx**2) ** 0.5, 0.001),
                    WOOD,
                    collision=False,
                )
            )
    for i in (-1, 1):
        pan.extend(
            [
                ra.Part(
                    f"end_{i + 1}",
                    (0, i * (r - 0.004), rim / 2),
                    (0.112, 0.007, rim),
                    tint,
                    visible=False,
                ),
                ra.Part(
                    f"side_{i + 1}",
                    (i * (r - 0.004), 0, rim / 2),
                    (0.007, 0.112, rim),
                    tint,
                    visible=False,
                ),
                ra.Part(
                    f"ear_{i + 1}",
                    (i * (r + 0.015), 0, rim * 0.80),
                    (0.046, 0.051, 0.013),
                    tint,
                    bevel=0.005,
                ),
            ]
        )
    solid = ra.Asset("cooking_vessel", tuple(p for p in pan if p.collision))
    if liquid:
        color = ra.Finish(liquid[0], 0.28)
        z = liquid[1]
        pan.append(
            ra.Part("surface", (0, 0, z - 0.001), (r - 0.009, 0.002), color, collision=False)
        )
        for i in range(27):
            rho = 0.092 * ((i + 0.3) / 27) ** 0.5
            tint = ra.Finish(tuple(min(v + 24, 255) for v in liquid[0]))
            pan.append(
                ra.Part(
                    f"texture_{i}",
                    (rho * cos(i * 2.4), rho * sin(i * 2.4), z),
                    (0.0018 + (i % 4) * 0.0009, 0.0012),
                    tint,
                    collision=False,
                )
            )
        if area.job.between and area.job.name not in {"mash_potatoes", "mash_and_fold"}:
            for i in range(24):
                t = (i + 0.5) * tau / 24
                rad = 0.049 if area.sign > 0 else 0.036
                pan.append(
                    ra.Part(
                        f"jet_{i}",
                        (rad * cos(t), rad * sin(t), -0.004),
                        (0.0028, 0.0076),
                        ra.Finish((62, 129, 231)),
                        collision=False,
                        profile=((0, -0.0038), (0.0028, -0.0038), (0.0027, 0.0002), (0, 0.0038)),
                    )
                )
    name = "cooking_vessel"
    unit = ra.Place(name, ra.Asset(name, pan), tuple(area.point(x, 0, GUARD)), area.base.yaw)
    area.places[name] = unit
    area.wells[name] = replace(unit, asset=solid)
    area.fixed.append(area.wells[name])
    return floor + GUARD


FILL = {
    "stir_soup": ((192, 75, 35), 0.053),
    "whisk_custard": ((241, 191, 94), 0.049),
    "mash_potatoes": ((239, 212, 158), 0.052),
    "oil_griddle": ((96, 77, 37), 0.015),
    "scrape_sauce": ((159, 57, 29), 0.048),
    "fold_polenta": ((227, 184, 88), 0.049),
    "egg_pot": ((163, 196, 195), 0.021),
    "bain_marie": ((138, 174, 177), 0.015),
}


def cook(area):
    from .hob_motion import HobMotion

    v, s = area.v, area.sign
    name, kind = area.job.name, area.job.goal
    x = burner_center(area)
    if area.job.between:
        liquid = FILL[name]
        vessel(area, x, "griddle" if name == "oil_griddle" else kind, liquid)
        k = s * (0.125, 0.158, 0.188)[v]
        y = (0.082, 0.095, 0.078)[v]
        d = s * (0.268, 0.284, 0.309)[v]
        h = area.dish("utensil_stand", k, y, 0.838, color=COLORS[v])
        g = area.dish("tool_rest", d, y - 0.013, 0.91)
        op = HobMotion(name, area.point(x, 0, GUARD), area.base.root[:3, :3], liquid[1], s)
        area.serve((k, y, h), (d, y - 0.013, g), process=op)
        return
    z = vessel(area, x, kind, FILL.get(kind))
    from_pan = kind in {
        "dim_sum_plates",
        "breakfast_platter",
        "pancake_stack",
        "egg_cups",
        "mushroom_hash",
    }
    stack = kind in {"pancake_stack", "mushroom_hash"}
    k = s * (0.162, 0.223, 0.25)[v]
    h = 0
    if stack:
        h = area.dish("breakfast_plate", k, 0, 1.42, color=COLORS[v])
    elif kind not in {"dim_sum_plates", "egg_cups", "egg_pot"}:
        h = area.tray(
            "platter" if from_pan else "prep_board",
            k,
            0,
            0.187,
            0.284,
            WHITE if from_pan else WOOD,
            0.009,
        )
    for i in range(2):
        sign = 2 * i - 1
        slot = (x, sign * 0.051, z)
        y = sign * (0.071 if v != 1 else 0.079)
        if not from_pan and v == 1:
            y = -y
        if kind in {"egg_cups", "egg_pot"}:
            h = area.fixture("egg_cup", k, y) if not i else second_cup(area, k, y)
        if kind == "dim_sum_plates":
            h = area.dish(f"plate_{i}", k, y, 1.01, color=COLORS[(v + i) % 3])
        if stack and i:
            # The first food body carries the second. Count upward contact
            # force from that body as support, just like a shelf.
            area.station.support_body = 0
            layer, _ = kitchen_piece(area.item, v)
            h += next(p for p in layer.parts if p.collision).size[-1]
        position = (k, 0 if stack else y, h)
        if from_pan:
            area.serve(slot, position)
        else:
            area.serve(position, slot)


def second_cup(area, x, y):
    from .prep import _fixture

    obj, h = _fixture("egg_cup", area.v)
    area.rest("second_egg_cup", obj, (x, y))
    return h


def burner_center(area):
    s = area.sign
    # Locate the burner center relative to the parked robot, independent of
    # the room's world rotation. Only the adjoining worktop is used to prep.
    oven = area.places["oven"]
    burner = "front_left" if s > 0 else "front_right"
    cap = next(p for p in oven.asset.parts if p.name == "cap_" + burner)
    c = oven.root[:3, :3] @ cap.center + oven.root[:3, 3]
    return float((c - area.point(0, 0)) @ area.base.root[:3, 0])
