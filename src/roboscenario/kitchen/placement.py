"""Fixed counter targets with an open well for the dishware."""

import numpy as np
import roboassets as ra


def landing(name, mug, base, x):
    asset = ra.load(name, fidelity="L1")
    goal = -np.copysign(0.12 if name == "cutting_board" else 0.155, x)
    point = mug.center + base.root[:3, 0] * (goal + 0.16)
    receiver = ra.Place("destination", asset, point, mug.yaw)
    half_x, half_y, height = asset.bounds[1]
    floor = height
    finish = asset.parts[0].finish
    walls = []
    if name in ("saucer", "bowl"):
        # The revolved glaze returns to the axis at the bottom of the well.
        glaze = next(p for p in asset.parts if p.name == "glaze")
        floor = glaze.center[2] + glaze.profile[-1][1]
        for i in (0, 1):
            for sign in (-1, 1):
                center = [0, 0, (height + floor) / 2]
                center[i] = sign * (half_x - 0.005)
                size = [2 * half_x, 2 * half_y, height - floor]
                size[i] = 0.01
                walls.append(ra.Part(f"rim_{len(walls)}", center, size, finish))
    surface = ra.Part("surface", (0, 0, floor / 2), (2 * half_x, 2 * half_y, floor), finish)
    pad = ra.Place(receiver.name, ra.Asset("landing_pad", (surface, *walls)), point, mug.yaw)
    return receiver, pad, float(floor)
