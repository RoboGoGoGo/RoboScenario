"""Multi-tool work at the front burner and the adjacent fixed countertop."""

from dataclasses import replace

import numpy as np
import roboassets as ra

from .cookware import FILL, GUARD, burner_center, vessel
from .finishes import STEEL
from .hob_motion import HobMotion
from .loading import scaled
from .prep import COLORS, CORK, WOOD
from .tabletop import lid


def pot_cover(v):
    factor = (1.224, 1.246, 1.265)[v]
    model = scaled(lid(), factor)
    color = (COLORS[v], WOOD, STEEL)[v]
    # Size the knob separately from the rim. Scaling the whole lid to
    # the saucepan left less than 1 mm per finger on the steel model.
    radius = 0.022 * factor
    parts = []
    for part in model.parts:
        if part.name == "knob":
            part = replace(part, size=(radius, part.size[1]))
        elif part.name == "disc":
            part = replace(part, finish=color)
        parts.append(part)
    rim, *neck = model.radial.sections
    radial = replace(
        model.radial, sections=(rim, *((z, radius + 0.001, wall) for z, _, wall in neck))
    )
    return replace(model, parts=tuple(parts), radial=radial), 0.038 * factor


def cook_service(area):
    job, v, s = area.job, area.v, area.sign
    x = burner_center(area)
    liquid = FILL[job.technique]
    grate = job.goal == "oiled_breakfast"
    h = vessel(area, x, "griddle" if grate else job.goal, liquid)

    def tool(i, method, source, target):
        if job.second:
            # The second tool returns to its own rest. Keep all three stands
            # at the front of the counter, below the edge of the upper cabinets.
            if i:
                start = end = area.tray("rest_1", *source, 0.082, 0.082, COLORS[(v + 1) % 3], 0.009)
            else:
                start = area.tray("stand_0", *source, 0.082, 0.087, COLORS[v], 0.009)
                end = area.tray("rest_0", *target, 0.082, 0.087, COLORS[v], 0.009)
        else:
            start = area.dish(f"stand_{i}", *source, 0.78, color=COLORS[(i + v) % 3])
            end = area.dish(f"rest_{i}", *target, 0.80)
        op = HobMotion(method, area.point(x, 0, GUARD), area.base.root[:3, :3], liquid[1], s)
        area.serve((*source, start), (*target, end), process=op)

    a = s * (0.119, 0.15, 0.177)[v]
    d = s * (0.276, 0.283, 0.296)[v]
    if job.goal == "soup_cover":
        tool(0, job.technique, (s * (0.209, 0.235, 0.261)[v], 0.118), (s * 0.333, 0.044))
        tile = ra.Part("pad", (0, 0, 0.006), (0.209, 0.192, 0.012), CORK, bevel=0.005)
        area.rest("lid_rest", ra.Asset("cork_tile", (tile,)), (s * 0.143, -0.033))
        area.serve((s * 0.143, -0.033, 0.012), (x, 0, GUARD + 0.075))
    elif grate:
        # On the side facing the camera, put the food in its own lane
        # next to the stove. Both brush stands stay in front of the upper
        # units, clear of the wrist during the vertical lift.
        if s > 0:
            tool(0, job.technique, (0.227, 0.078), (0.347, 0.078))
            z = area.tray("griddle_prep", 0.111, 0.030, 0.104, 0.25, lip=0.009)
            first, second = (0.111, 0.105), (0.111, -0.045)
        else:
            tool(0, job.technique, (a, 0.078), (d, 0.078))
            z = area.tray("griddle_prep", s * 0.206, -0.066, 0.248, 0.110, lip=0.009)
            first, second = (s * 0.142, -0.066), (s * 0.267, -0.066)
        area.serve((*first, z), (x, -0.051, h))
        area.serve((*second, z), (x, 0.051, h))
    else:
        start = s * (0.089, 0.109, 0.135)[v]
        hold = (start + s * 0.099, 0.119)
        tool(0, job.technique, (start, 0.082), (start + s * 0.198, 0.059))
        tool(1, job.second, hold, hold)


def verify_cooking(job, local, fixtures):
    for i in job.processed:
        if np.linalg.norm(local[i, :2] - fixtures[f"rest_{i}"][:2]) > 0.012:
            raise ValueError("Cooking utensil not on its own rest")
    pan = fixtures["cooking_vessel"]
    if job.goal == "soup_cover":
        gap = local[1] - pan
        if np.linalg.norm(gap[:2]) > 0.012 or abs(gap[2] - 0.075) > 0.002:
            raise ValueError("Cover must be centered on the rim")
    if job.goal == "oiled_breakfast":
        expected = pan + np.asarray([[0, -0.051, 0.008], [0, 0.051, 0.008]])
        if np.linalg.norm(local[1:] - expected, axis=1).max() > 0.013:
            raise ValueError("Place the potato cake behind the mushrooms")
