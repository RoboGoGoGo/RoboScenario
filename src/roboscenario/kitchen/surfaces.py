"""Cleaning pads, work surfaces and their actual contact heights."""

from math import cos, sin, tau

import roboassets as ra

from . import surface_jobs as jobs
from .finishes import DARK, STEEL, WHITE
from .prep import COLORS, CORK, WOOD
from .surface_motion import Stroke, tray_offset
from .tabletop import prop


def pad(key, v):
    from .loading import scaled

    if key in jobs.CLOTHS:
        # Six folds give the gripper a portion to hold above the cloth.
        folds = [
            ra.Part(
                f"fold_{i}",
                (0, 0, 0.004 + i * 0.008),
                (0.064, 0.110, 0.008),
                COLORS[v] if i % 2 else WHITE,
                bevel=0.0039,
            )
            for i in range(6)
        ]
        scale = (0.90, 0.95, 1)[v]
        return scaled(prop(key, (0.064, 0.110, 0.048), 0.071, folds), scale), 0.024 * scale
    brush = key in jobs.SCRUBS
    tint = COLORS[v]
    radius = (0.028, 0.031, 0.033)[v]
    parts = []
    if brush:
        parts.append(ra.Part("block", (0, 0, 0.044), (radius, 0.054), tint))
        parts.append(ra.Part("cap", (0, 0, 0.070), (radius - 0.002, 0.006), WOOD))
        for ring, count, r in ((0, 6, 0.008), (1, 12, 0.017), (2, 19, radius - 0.002)):
            for i in range(count):
                t = tau * i / count
                parts.append(
                    ra.Part(
                        f"bristles_{ring}_{i}",
                        (r * cos(t), r * sin(t), 0.009),
                        (0.003, 0.018),
                        CORK if ring == 2 else WHITE,
                    )
                )
    else:
        parts.extend(
            [
                ra.Part("buff", (0, 0, 0.006), (radius, 0.012), WHITE),
                ra.Part("grip", (0, 0, 0.024), (radius, 0.025), tint),
                ra.Part("seam", (0, 0, 0.036), (radius - 0.002, 0.002), WOOD),
            ]
        )
    h = 0.073 if brush else 0.037
    return prop(key, (radius, h), 0.045, parts), h / 2


def surface(area):
    job = area.job
    v, s = area.v, area.sign
    kind = job.goal
    h = 0.0
    if kind in ("baking_sheet", "serving_tray"):
        h = area.tray(
            kind,
            0,
            0,
            0.242,
            0.279,
            STEEL if kind == "baking_sheet" else WOOD,
            0.018 if kind == "baking_sheet" else 0.009,
        )
    elif kind == "round_platter":
        h = area.dish(kind, 0, 0, 2.04, color=WHITE)
    elif kind in ("cutting_board", "butcher_block", "coffee_mat"):
        mat = kind == "coffee_mat"
        block = kind == "butcher_block"
        w, d = 0.246, 0.265
        h = 0.006 if mat else 0.028 if block else 0.013
        parts = [ra.Part("surface", (0, 0, h / 2), (w, d, h), DARK if mat else WOOD, bevel=0.0025)]
        if mat:
            for side in (-1, 1):
                for i in range(32):
                    t = tau * i / 32
                    parts.append(
                        ra.Part(
                            f"ring_{side + 1}_{i}",
                            (0.060 * side + 0.051 * cos(t), 0.051 * sin(t), h),
                            (0.0055, 0.0002),
                            COLORS[v],
                            collision=False,
                        )
                    )
        else:
            for i in range(12):
                parts.append(
                    ra.Part(
                        f"lamination_{i}",
                        ((i - 5.5) * 0.020, 0, h),
                        (0.019, d - 0.006, 0.0003),
                        CORK if i % 3 == 0 else WOOD,
                        collision=False,
                    )
                )
        area.rest(kind, ra.Asset(kind, parts), (0, 0))
    x = s * (0.181, 0.201, 0.222)[v]
    y = (0.067, -0.055, -0.009)[v]
    dest = -s * tray_offset(kind, v)
    area.tray("drying_tray", dest, 0, 0.132, 0.201, COLORS[v], 0.015)
    stroke = Stroke(job.name, area.point(0, 0, h), area.base.root[:3, :3], s)
    area.serve((x, y), (dest, 0, 0.006), process=stroke)
