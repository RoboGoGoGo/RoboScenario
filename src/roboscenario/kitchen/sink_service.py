"""Serve rinsed items and dry accessories on removable sink boards."""

import numpy as np
import roboassets as ra

from .assembly import container
from .finishes import DARK, STEEL, WHITE
from .loading import scaled
from .prep import COLORS, WOOD
from .procedure_jobs import PARERS
from .tabletop import prop
from .washing import SURFACE, Rinse, bridge, water


def accessory(key, v):
    if key in PARERS:
        # Center the jaws over the balanced part of the handle. A grasp
        # behind the balance point lets the parer pitch over in transit.
        # The covered blade points away from the robot.
        size = (0.89, 0.947, 1.0)[v]
        material = (WOOD, DARK, COLORS[v])[v]
        parts = [
            ra.Part("grip", (0, 0.040, 0.015), (0.026, 0.122, 0.03), material, bevel=0.008),
            ra.Part("ferrule", (0, -0.024, 0.014), (0.026, 0.006, 0.026), STEEL, bevel=0.002),
            ra.Part("guard", (0, -0.061, 0.005), (0.026, 0.068, 0.010), STEEL, bevel=0.004),
            ra.Part("edge", (-0.012, -0.061, 0.010), (0.002, 0.063, 0.002), WHITE),
            ra.Part("tip", (0.002, -0.094, 0.005), (0.007, 0.009), STEEL),
        ]
        for i in (-1, 1):
            parts.append(
                ra.Part(f"rivet_{i + 1}", (0, 0.040 + i * 0.033, 0.03), (0.003, 0.001), STEEL)
            )
        return scaled(prop(key, (0.026, 0.203, 0.03), 0.065, parts), size), 0.016 * size
    # An upright travel-size pump bottle with a short spout and intake collar.
    height = (0.059, 0.062, 0.067)[v]
    r = (0.027, 0.029, 0.025)[v]
    parts = [
        ra.Part("bottle", (0, 0, height / 2), (r, height), COLORS[v]),
        ra.Part("band", (0, 0, height * 0.35), (r + 0.0003, 0.014), WHITE),
        ra.Part("neck", (0, 0, height + 0.004), (0.016, 0.008), STEEL),
        ra.Part("stem", (0, 0, height + 0.012), (0.006, 0.011), WHITE),
        ra.Part("head", (0, -0.010, height + 0.019), (0.016, 0.042, 0.008), DARK, bevel=0.003),
        ra.Part("nozzle", (0, -0.027, height + 0.014), (0.004, 0.008), DARK),
    ]
    return prop(key, (r, height), 0.083, parts), height / 2


def wash_service(area):
    water(area)
    s, v = area.sign, area.v
    kind = area.job.goal
    z = bridge(area, "wash_board", s, draining=False)
    h = bridge(area, kind, -s, draining=kind != "juice_station")

    def take(source, goal, depth=0.014):
        rinse = None
        if area.loaded in area.job.processed:
            bath = area.point(0, (-0.033, -0.067, -0.007)[v], SURFACE)
            rinse = Rinse(bath, area.base.root[:3, 0], depth, s)
        area.serve(source, goal, process=rinse)

    a = s * (0.177, 0.282, 0.289)[v]
    b = s * 0.47 - a
    dest = -s * (0.183, 0.28, 0.283)[v]
    other = -s * 0.47 - dest
    if kind == "tea_station":
        # Leave room to open both fingers beside the saucers on the last drop.
        dest = -s * (0.174, 0.291, 0.295)[v]
        other = -s * 0.47 - dest
    if kind == "snack_tin":
        lid = container(area, "vegetable_tin", -s * 0.235, -0.026, h)
        # The spout swivels across the rear of the negative-x board.
        # Leave its entire projected width free during the vertical lid lift.
        supply_y, lid_y = (0.105, -0.043) if s < 0 else (0.090, -0.081)
        for i, x in zip((-1, 1), (a, b), strict=True):
            take((x, supply_y, z), (-s * 0.235, -0.026 + i * 0.042, h + 0.008), 0.022)
        take((s * 0.235, lid_y, z), (-s * 0.235, -0.026, lid))
    elif kind == "flatware_board":
        # Leave the rear of both boards free for the faucet. The wrist
        # lens projects behind the fingers during the vertical reach.
        take((a, 0.118, z), (-s * 0.235, 0.118, h))
        for i, x in zip((1, -1), (a, b), strict=True):
            take((x, -0.043, z), (-s * 0.235 + i * 0.056, -0.043, h))
    elif kind == "sink_caddy":
        take((a, 0.081, z), (dest, 0.081, h))
        take((b, -0.037, z), (other, -0.037, h))
        take((a, -0.073, z), (dest, -0.073, h))
    else:
        cups = kind == "tea_station"
        for i in (-1, 1):
            # Keep the wrist in front of the open faucet during release.
            y = 0.005 + i * 0.073
            out = h
            if cups:
                out += area.dish(f"cup_rest_{i + 1}", dest, y, 0.84, color=COLORS[(i + v) % 3], z=h)
            take((a, y, z), (dest, y, out), 0.021)
        take((b, -0.021, z), (other, -0.021, h))


def verify_service(job, local, fixtures):
    c = fixtures[job.goal]
    p = local - c
    if np.abs(p[:, 0]).max() > 0.10 or np.abs(p[:, 1]).max() > 0.16:
        raise ValueError("Item off the drain board")
    if job.goal == "snack_tin":
        tin = fixtures["vegetable_tin"]
        expected = tin + np.array([[0, -0.042, 0.008], [0, 0.042, 0.008], [0, 0, 0.068]])
        if (
            np.linalg.norm(local - expected, axis=1).max() > 0.013
            or abs(local[2, 2] - expected[2, 2]) > 0.002
        ):
            raise ValueError("Vegetables or lid out of place")
    elif job.goal == "flatware_board":
        if min(p[0, 1] - p[1, 1], p[0, 1] - p[2, 1]) < 0.14 or p[1, 0] - p[2, 0] < 0.09:
            raise ValueError("Flatware not arranged left to right behind the napkin")
    elif job.goal == "sink_caddy":
        if (
            p[0, 1] - p[2, 1] < 0.138
            or abs(p[0, 0] - p[2, 0]) > 0.022
            or abs(p[1, 0] - p[0, 0]) < 0.072
        ):
            raise ValueError("Separate the brush and place soap behind the sponge")
    else:
        if (
            p[1, 1] - p[0, 1] < 0.126
            or abs(p[0, 0] - p[1, 0]) > 0.022
            or abs(p[0, 0] - p[2, 0]) < 0.072
        ):
            raise ValueError("Reserve a separate lane for the tool")
        if job.goal == "tea_station":
            for i in (0, 1):
                if np.linalg.norm(local[i, :2] - fixtures[f"cup_rest_{i * 2}"][:2]) > 0.012:
                    raise ValueError("Cup missing from saucer")
