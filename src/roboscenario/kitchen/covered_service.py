"""Lid parking and service around closed containers on real kitchen surfaces."""

import numpy as np
import roboassets as ra

from .assembly import container
from .cookware import GUARD, burner_center
from .prep import COLORS, CORK, WOOD


def under_lid(area, legs):
    v, s = area.v, area.sign
    kind = area.job.goal
    steamer = kind == "covered_steamer"
    x = s * (0.148, 0.16, 0.178)[v]
    y = (0.024, -0.009, -0.025)[v]
    park = -s * 0.054
    side = -s * 0.234
    base = 0
    if steamer:
        x, y = burner_center(area), 0
        park = s * (0.130, 0.109, 0.101)[v]
        side = s * (0.305, 0.296, 0.282)[v]
        base = GUARD
    h = container(
        area, kind, x, y, base, WOOD if kind in {"bread_keeper", "covered_steamer"} else None
    )
    food = base + 0.008
    if steamer:
        # Thin bamboo slats form the basket insert above the burner.
        slats = tuple(
            ra.Part(
                f"slat_{i + 5}",
                (i * 0.014, 0, 0.001),
                (0.012, 2 * np.sqrt(0.081**2 - (abs(i) * 0.014 + 0.006) ** 2), 0.002),
                WOOD,
                collision=False,
            )
            for i in range(-5, 6)
        )
        bed = ra.Part("bed", (0, 0, 0.001), (0.081, 0.002), WOOD, visible=False)
        area.rest("basket_insert", ra.Asset("basket", (bed, *slats)), (x, y, food))
        food += 0.002
    lid = (x, y, h)
    # Support the whole disc on a flat cork tile. A narrow round trivet
    # leaves the lid perimeter unsupported and can rock after release.
    z = 0.014
    w = (0.209, 0.216, 0.222)[v]
    tile = ra.Part("pad", (0, 0, z / 2), (w, w, z), CORK, bevel=0.006)
    area.rest("trivet", ra.Asset("cork_tile", (tile,)), (park, 0))
    legs.put(lid, (park, 0, z))
    if kind in {"cookie_tin", "covered_steamer"}:
        p = area.tray("supply_board", side, 0, 0.112, 0.239, lip=0.007)
        for i in (-1, 1):
            legs.put((side, i * 0.064, p), (x, y + i * 0.042, food))
        legs.move(lid)
    elif kind == "lunch_exchange":
        z = area.dish("rice_plate", side, -0.075, 0.94, color=COLORS[v])
        w = area.dish("dumpling_plate", side, 0.075, 0.94)
        legs.put((x, y, food), (side, -0.075, z))
        legs.put((side, 0.075, w), (x, y, food))
        legs.move(lid)
    elif kind == "bread_keeper":
        z = area.dish("bread_plate", side, -0.067, 1.01)
        legs.put((x, y, food), (side, -0.067, z))
        legs.move(lid)
        w = area.dish("jam_saucer", side, 0.073, 0.88, color=COLORS[v])
        # Leave the jar at the front, outside the arm shadow as the lid closes.
        legs.put((s * 0.035, 0.149), (side, 0.073, w))
    else:
        raise ValueError(kind)
